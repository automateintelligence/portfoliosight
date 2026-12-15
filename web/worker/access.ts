// Tester login (otp-login spec 4.5): while `PS_LOGIN` is "access", every apex request must carry
// a Cloudflare Access assertion that verifies here. Cloudflare's login page and session are in
// front; this check makes sure the hostname serves nothing if the Access app is deleted, moved
// or overridden, or if a request reaches the Worker without Cloudflare's decision.
//
// Fail closed: any doubt is a refusal, and a refusal never throws to the caller. The claims are
// used for the pass decision only: nothing from the token is logged, stored or forwarded
// (spec 4.10). After SecuritySight's `frontend/functions/api/[[path]].js`.
//
// This module must load in plain Node (unit tests): nothing is imported from `cloudflare:*`.

export interface AccessEnv {
  PS_ACCESS_TEAM_DOMAIN?: string;
  PS_ACCESS_AUD?: string;
}

export type AccessVerdict = { ok: true; subject: "email" | "common_name" } | { ok: false; reason: "missing" | "invalid" | "certs" };

export interface AccessDeps {
  fetchCerts: (url: string, init: RequestInit) => Promise<Response>;
  nowMs: () => number;
}

export const ACCESS_HEADER = "Cf-Access-Jwt-Assertion";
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

const nonEmpty = (value: unknown): boolean => typeof value === "string" && value.length > 0;

/** The claims checks of spec 4.5, cheap and before any network; the subject, or `null` to refuse. */
function checkClaims(claims: Record<string, unknown>, issuer: string, audience: string, nowS: number): "email" | "common_name" | null {
  if (claims.iss !== issuer) return null;
  const aud = claims.aud;
  const audiences = Array.isArray(aud) ? aud : [aud];
  if (!audiences.some((entry) => entry === audience)) return null;
  if (typeof claims.exp !== "number" || !Number.isInteger(claims.exp) || claims.exp <= nowS) return null;
  if (claims.nbf !== undefined && (typeof claims.nbf !== "number" || !Number.isInteger(claims.nbf) || claims.nbf > nowS)) return null;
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
 * The key for `kid`: from the cache while it is younger than CERTS_TTL_MS, otherwise freshly
 * read. A `kid` the fresh cache lacks makes one refetch. `"certs"` when the keys cannot be read.
 */
async function keyFor(issuer: string, kid: string, deps: AccessDeps): Promise<JsonWebKey | null | "certs"> {
  const now = deps.nowMs();
  const fresh = certs !== null && certs.issuer === issuer && now - certs.readAt < CERTS_TTL_MS;
  if (fresh && certs !== null) {
    const cached = certs.keys.get(kid);
    if (cached !== undefined) return cached;
  }
  const keys = await readCerts(issuer, deps);
  if (keys === null) return "certs";
  certs = { keys, readAt: now, issuer };
  return keys.get(kid) ?? null;
}

async function signatureVerifies(key: JsonWebKey, signingInput: string, signature: Uint8Array): Promise<boolean> {
  try {
    const publicKey = await crypto.subtle.importKey("jwk", key, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    return await crypto.subtle.verify("RSASSA-PKCS1-v1_5", publicKey, signature, encoder.encode(signingInput));
  } catch {
    return false;
  }
}

/** Spec 4.5: whether the request carries a valid Access assertion for this app. Never throws. */
export async function verifyAccess(request: Request, env: AccessEnv, deps: AccessDeps): Promise<AccessVerdict> {
  try {
    const issuer = configuredIssuer(env);
    const audience = env.PS_ACCESS_AUD;
    if (issuer === null || !audience) return refuse("certs");

    const assertion = request.headers.get(ACCESS_HEADER);
    if (!assertion) return refuse("missing");
    const parts = assertion.split(".");
    if (parts.length !== 3) return refuse("invalid");
    const [encodedHeader, encodedClaims, encodedSignature] = parts;
    const header = jsonObject(encodedHeader);
    if (header === null || header.alg !== "RS256" || typeof header.kid !== "string") return refuse("invalid");
    const claims = jsonObject(encodedClaims);
    const signature = base64UrlBytes(encodedSignature);
    if (claims === null || signature === null) return refuse("invalid");
    const subject = checkClaims(claims, issuer, audience, Math.floor(deps.nowMs() / 1000));
    if (subject === null) return refuse("invalid");

    const key = await keyFor(issuer, header.kid, deps);
    if (key === "certs") return refuse("certs");
    if (key === null) return refuse("invalid");
    if (!(await signatureVerifies(key, `${encodedHeader}.${encodedClaims}`, signature))) return refuse("invalid");
    return { ok: true, subject };
  } catch {
    return refuse("invalid");
  }
}
