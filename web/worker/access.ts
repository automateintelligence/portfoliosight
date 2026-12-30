// Tester login (otp-login spec 4.5): while `PS_LOGIN` is "access", every apex request must carry
// a Cloudflare Access assertion that verifies here. Cloudflare's login page and session are in
// front; this check makes sure the hostname serves nothing if the Access app is deleted, moved
// or overridden, or if a request reaches the Worker without Cloudflare's decision.
//
// Fail closed: any doubt is a refusal, and a refusal never throws to the caller. The claims are
// used for the pass decision and, the address only, for the access level (admin.ts, access levels
// spec 4): nothing from the token is logged, stored or forwarded (spec 4.10). After SecuritySight's `frontend/functions/api/[[path]].js`.
//
// This module must load in plain Node (unit tests): nothing is imported from `cloudflare:*`.

import { jsonError } from "./share";

export interface AccessEnv {
  PS_ACCESS_TEAM_DOMAIN?: string;
  PS_ACCESS_AUD?: string;
  /** Unix seconds: a login made before this moment counts no more. The way to sign everyone out of the site's own cookie. */
  PS_LOGIN_NOT_BEFORE?: string;
}

/** `email` is the verified token's address in lower case, or `null` for a service token. */
export type AccessVerdict = { ok: true; subject: "email" | "common_name"; email: string | null } | { ok: false; reason: "missing" | "invalid" | "certs" };

export interface AccessDeps {
  fetchCerts: (url: string, init: RequestInit) => Promise<Response>;
  nowMs: () => number;
}

export const ACCESS_HEADER = "Cf-Access-Jwt-Assertion";
/**
 * The site's own cookie with the same assertion, for addresses that Cloudflare's login does not stand in
 * front of. Not Cloudflare's `CF_Authorization`: Cloudflare keeps that one from the Worker.
 */
export const LOGIN_COOKIE = "ps_login";
const LOGIN_COOKIE_VALUE = /(?:^|;\s*)ps_login=([^;]+)/;
export const CERTS_PATH = "/cdn-cgi/access/certs";
export const CERTS_TTL_MS = 5 * 60_000;

const BASE64URL = /^[A-Za-z0-9_-]+$/;
const decoder = new TextDecoder();
const encoder = new TextEncoder();

// The signing keys by `kid`, held per isolate for CERTS_TTL_MS from the moment they were read.
let certs: { keys: Map<string, JsonWebKey>; readAt: number; issuer: string } | null = null;

const refuse = (reason: "missing" | "invalid" | "certs"): AccessVerdict => ({ ok: false, reason });

function base64UrlBytes(value: string): Uint8Array | null {
  if (!BASE64URL.test(value)) return null;
  const padded = value.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (value.length % 4)) % 4);
  try {
    return Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
  } catch {
    return null;
  }
}

function jsonObject(value: string): Record<string, unknown> | null {
  const bytes = base64UrlBytes(value);
  if (bytes === null) return null;
  try {
    const parsed: unknown = JSON.parse(decoder.decode(bytes));
    return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed) ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** The issuer (`https://<team>.cloudflareaccess.com`, one trailing slash allowed) or `null` when misconfigured. */
function configuredIssuer(env: AccessEnv): string | null {
  const raw = env.PS_ACCESS_TEAM_DOMAIN;
  if (!raw) return null;
  const issuer = raw.endsWith("/") ? raw.slice(0, -1) : raw;
  try {
    const url = new URL(issuer);
    return url.protocol === "https:" && url.origin === issuer ? issuer : null;
  } catch {
    return null;
  }
}

const nonEmpty = (value: unknown): value is string => typeof value === "string" && value.length > 0;

/** `value` with A to Z in lower case. Nothing else changes: a letter outside ASCII must not become a listed one. */
export const lowerAscii = (value: string): string => value.replace(/[A-Z]+/g, (letters) => letters.toLowerCase());

/** The claims checks of spec 4.5, cheap and before any network; the subject, or `null` to refuse. */
function checkClaims(claims: Record<string, unknown>, issuer: string, audience: string, nowS: number, notBefore: string | undefined): "email" | "common_name" | null {
  if (claims.iss !== issuer) return null;
  const aud = claims.aud;
  const audiences = Array.isArray(aud) ? aud : [aud];
  if (!audiences.some((entry) => entry === audience)) return null;
  if (typeof claims.exp !== "number" || !Number.isInteger(claims.exp) || claims.exp <= nowS) return null;
  if (claims.nbf !== undefined && (typeof claims.nbf !== "number" || !Number.isInteger(claims.nbf) || claims.nbf > nowS)) return null;
  if (notBefore !== undefined && !(/^\d{10}$/.test(notBefore) && typeof claims.iat === "number" && claims.iat >= Number(notBefore))) return null;
  if (nonEmpty(claims.email)) return "email";
  if (nonEmpty(claims.common_name)) return "common_name";
  return null;
}

/** Reads the certs; the keys by `kid`, or `null` on any failure (which replaces nothing). */
async function readCerts(issuer: string, deps: AccessDeps): Promise<Map<string, JsonWebKey> | null> {
  try {
    const response = await deps.fetchCerts(`${issuer}${CERTS_PATH}`, { redirect: "manual" });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    const list = typeof body === "object" && body !== null ? (body as { keys?: unknown }).keys : undefined;
    if (!Array.isArray(list)) return null;
    const keys = new Map<string, JsonWebKey>();
    for (const entry of list) {
      const kid = typeof entry === "object" && entry !== null ? (entry as { kid?: unknown }).kid : undefined;
      if (typeof kid === "string") keys.set(kid, entry as JsonWebKey);
    }
    return keys;
  } catch {
    return null;
  }
}

/**
 * The key for `kid` and when it was read: from the cache while it is younger than
 * CERTS_TTL_MS, otherwise freshly read. A `kid` the fresh cache lacks makes one refetch.
 * `"certs"` when the keys cannot be read.
 */
async function keyFor(issuer: string, kid: string, deps: AccessDeps): Promise<{ key: JsonWebKey; readAt: number } | null | "certs"> {
  const asked = deps.nowMs();
  const fresh = certs !== null && certs.issuer === issuer && asked - certs.readAt < CERTS_TTL_MS;
  if (fresh && certs !== null) {
    const cached = certs.keys.get(kid);
    if (cached !== undefined) return { key: cached, readAt: certs.readAt };
  }
  const keys = await readCerts(issuer, deps);
  if (keys === null) return "certs";
  // an answer that took the whole TTL to arrive may hold a key rotated out meanwhile: unused
  if (deps.nowMs() - asked >= CERTS_TTL_MS) return "certs";
  certs = { keys, readAt: asked, issuer };
  const key = keys.get(kid);
  return key === undefined ? null : { key, readAt: asked };
}

async function signatureVerifies(key: JsonWebKey, signingInput: string, signature: Uint8Array): Promise<boolean> {
  try {
    const publicKey = await crypto.subtle.importKey("jwk", key, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    return await crypto.subtle.verify("RSASSA-PKCS1-v1_5", publicKey, signature, encoder.encode(signingInput));
  } catch {
    return false;
  }
}

/**
 * Spec 4.5: whether the request carries a valid Access assertion for this app. `cookie`: the site's
 * own cookie counts too, with the same checks. Never throws.
 */
export async function verifyAccess(request: Request, env: AccessEnv, deps: AccessDeps, cookie = false): Promise<AccessVerdict> {
  try {
    const issuer = configuredIssuer(env);
    const audience = env.PS_ACCESS_AUD;
    if (issuer === null || !audience) return refuse("certs");

    const assertion = request.headers.get(ACCESS_HEADER) ?? (cookie ? LOGIN_COOKIE_VALUE.exec(request.headers.get("cookie") ?? "")?.[1] : null);
    if (!assertion) return refuse("missing");
    const parts = assertion.split(".");
    if (parts.length !== 3) return refuse("invalid");
    const [encodedHeader, encodedClaims, encodedSignature] = parts;
    const header = jsonObject(encodedHeader);
    if (header === null || header.alg !== "RS256" || typeof header.kid !== "string") return refuse("invalid");
    const claims = jsonObject(encodedClaims);
    const signature = base64UrlBytes(encodedSignature);
    if (claims === null || signature === null) return refuse("invalid");
    const subject = checkClaims(claims, issuer, audience, Math.floor(deps.nowMs() / 1000), env.PS_LOGIN_NOT_BEFORE);
    if (subject === null) return refuse("invalid");

    const found = await keyFor(issuer, header.kid, deps);
    if (found === "certs") return refuse("certs");
    if (found === null) return refuse("invalid");
    if (!(await signatureVerifies(found.key, `${encodedHeader}.${encodedClaims}`, signature))) return refuse("invalid");
    // time again, at the moment of the answer: the key must still be within its 5 minutes and
    // the token must not have expired while the keys were read or the signature checked
    const answeredAt = deps.nowMs();
    if (answeredAt - found.readAt >= CERTS_TTL_MS) return refuse("certs");
    if (checkClaims(claims, issuer, audience, Math.floor(answeredAt / 1000), env.PS_LOGIN_NOT_BEFORE) === null) return refuse("invalid");
    return { ok: true, subject, email: subject === "email" && nonEmpty(claims.email) ? lowerAscii(claims.email) : null };
  } catch {
    return refuse("invalid");
  }
}

// The only request headers the static assets get while the login is on: what a static file's
// answer depends on (content negotiation, conditional and range requests, and the fetch
// metadata the single-page fallback reads for navigations). Built from nothing, like
// forward()'s upstream headers, so no assertion, cookie or identity header can pass (spec 4.10).
const ASSET_HEADERS = [
  "accept",
  "accept-encoding",
  "accept-language",
  "cache-control",
  "if-match",
  "if-modified-since",
  "if-none-match",
  "if-range",
  "if-unmodified-since",
  "range",
  "sec-fetch-dest",
  "sec-fetch-mode",
  "sec-fetch-site",
  "sec-fetch-user",
];

/** The request as the static assets get it while the login is on: its URL and method, the allow-listed headers, no body. */
export function forAssets(request: Request): Request {
  const headers = new Headers();
  for (const name of ASSET_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  // no body: a static file answers without one
  return new Request(request.url, { method: request.method, headers, redirect: "manual" });
}

// The refusal pages (spec 4.5, 8), in the style of the preview page: self-contained, no script,
// one link to the home page, which Cloudflare's login stands in front of.
function loginPage(line: string): string {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Sign in to PortfolioSight</title>
<style>
html,body{height:100%;margin:0}
body{display:flex;align-items:center;justify-content:center;background:#141417;color:#e8e8ea;font-family:system-ui,sans-serif}
main{max-width:28rem;padding:2rem;text-align:center}
h1{font-size:1.25rem;font-weight:600;margin:0 0 .75rem}
p{margin:0;color:#a0a0a8;line-height:1.5}
a{color:#e8e8ea}
</style>
</head>
<body>
<main>
<h1>Sign in to PortfolioSight</h1>
<p>${line}</p>
</main>
</body>
</html>
`;
}

const SIGN_IN_PAGE = loginPage('This site is open to invited testers. <a href="/">Open the home page</a> to sign in with your email address.');
const UNAVAILABLE_PAGE = loginPage('Sign-in is not available right now. <a href="/">Try again</a> in a few minutes.');

/**
 * The answer to a refused request: 401 when there is no valid assertion (sign in), 503 when it
 * cannot be checked (`certs`: the keys cannot be read or the login is not configured). Pages
 * get an HTML page, `/api/*` the JSON error shape.
 */
export function accessRefusal(reason: "missing" | "invalid" | "certs", isApi: boolean): Response {
  const unavailable = reason === "certs";
  if (isApi) {
    return unavailable
      ? jsonError(503, "login_unavailable", "Sign-in is not available right now")
      : jsonError(401, "login_required", "Sign in to use PortfolioSight");
  }
  return new Response(unavailable ? UNAVAILABLE_PAGE : SIGN_IN_PAGE, {
    status: unavailable ? 503 : 401,
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex" },
  });
}
