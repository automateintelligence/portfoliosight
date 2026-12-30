// The site's own login with a mailed code (free login spec 5): codes, tries and sessions, and the calls
// the Worker makes to them. The tables are in the store of access requests (accessRequests.ts), so one
// step deletes a person's requests, codes and sessions together.
//
// Stored: SHA-256 hashes of the ticket, code and session, the address each belongs to, and for the limits
// a salted hash of the visitor and of the address, for 24 hours. No log line names any of them.
//
// This module must load in plain Node (unit tests).

import { jsonError, jsonResponse } from "./share";
import { sha256Hex, visitorNetwork } from "./tickerRequests";

export const SESSION_COOKIE = "ps_session";
/** Readable by the page and no credential: it only tells the page to call `/free/api`. */
export const FREE_COOKIE = "ps_free";
export const FREE_API = "/free/api/";
/** Kept after Sign out: this browser signed in with an address before, so its next code comes out of the kept share. Opens nothing. */
export const KNOWN_COOKIE = "ps_known";
const KNOWN_S = 365 * 24 * 3600;
export const SESSION_S = 30 * 24 * 3600;
export const CODE_S = 15 * 60;
export const MAX_TRIES = 5;
export const MAX_CODES_VISITOR_ADDRESS_HOUR = 5;
export const MAX_CODES_VISITOR_DAY = 10;
export const MAX_CODES_ADDRESS_HOUR = 10;
/** Each of the two shares: everyone, and browsers that signed in with the address before. */
export const MAX_MAILS_DAY = 200;
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

export interface FreeLoginEnv {
  /** "on" opens the sign-in with a mailed code; it needs `PS_LOGIN` "access" too. */
  PS_FREE_LOGIN?: string;
  PS_LOGIN?: string;
  ACCESS_REQUESTS: DurableObjectNamespace;
}

export const freeLoginOn = (env: FreeLoginEnv) => env.PS_FREE_LOGIN === "on" && env.PS_LOGIN === "access";

const encoder = new TextEncoder();
const hex = (bytes: Uint8Array) => Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
const secret = () => hex(crypto.getRandomValues(new Uint8Array(32)));
const SECRET = /^[0-9a-f]{64}$/;
const CODE = /^\d{6}$/;

/** Six digits, each code as likely as any other. */
function newCode(): string {
  const limit = Math.floor(2 ** 32 / 1_000_000) * 1_000_000;
  for (;;) {
    const [value] = crypto.getRandomValues(new Uint32Array(1));
    if (value < limit) return String(value % 1_000_000).padStart(6, "0");
  }
}

/** Both are SHA-256 in hex, so their lengths are equal. */
const sameHash = (a: string, b: string) => crypto.subtle.timingSafeEqual(encoder.encode(a), encoder.encode(b));

/**
 * The login's tables and rules. In each step every hash is made first; the checks and writes then run
 * without an `await`, so tries at the same moment cannot pass a limit together.
 */
export class LoginTables {
  constructor(private readonly sql: SqlStorage) {
    sql.exec("CREATE TABLE IF NOT EXISTS login_codes (ticket TEXT PRIMARY KEY, email TEXT NOT NULL, code TEXT NOT NULL, real INTEGER NOT NULL, tries INTEGER NOT NULL DEFAULT 0, expires INTEGER NOT NULL)");
    sql.exec("CREATE TABLE IF NOT EXISTS login_asks (at INTEGER NOT NULL, visitor TEXT NOT NULL, address TEXT NOT NULL, share TEXT NOT NULL)");
    sql.exec("CREATE TABLE IF NOT EXISTS login_sessions (session TEXT PRIMARY KEY, email TEXT NOT NULL, expires INTEGER NOT NULL)");
    sql.exec("CREATE TABLE IF NOT EXISTS login_known (proof TEXT PRIMARY KEY, email TEXT NOT NULL, expires INTEGER NOT NULL)");
    sql.exec("CREATE TABLE IF NOT EXISTS login_salt (salt TEXT NOT NULL)");
  }

  async handle(path: string, body: Record<string, unknown>): Promise<Response> {
    const { email, ip, listed, ticket, code, session, known } = body;
    const proof = typeof known === "string" ? known : "";
    if (path === "/login/ask" && typeof email === "string" && typeof ip === "string" && typeof listed === "boolean") return jsonResponse(200, await this.ask(email, ip, listed, proof));
    if (path === "/login/pending" && typeof ticket === "string") return jsonResponse(200, this.pending(await sha256Hex(ticket)));
    if (path === "/login/try" && typeof ticket === "string" && typeof code === "string") return jsonResponse(200, await this.try(ticket, code, proof, typeof session === "string" ? session : ""));
    if (path === "/login/session" && typeof session === "string") return jsonResponse(200, this.session(await sha256Hex(session)));
    if (path === "/login/end" && typeof session === "string") {
      this.sql.exec("DELETE FROM login_sessions WHERE session = ?", await sha256Hex(session));
      return jsonResponse(200, { ended: true });
    }
    return jsonError(400, "invalid_request", "No such login step");
  }

  /** Ends the sessions and open codes of one person. */
  forget(email: string): void {
    for (const table of ["login_sessions", "login_codes", "login_known"]) this.sql.exec(`DELETE FROM ${table} WHERE email = ?`, email);
  }

  private count(query: string, ...bindings: (string | number)[]): number {
    return Number(this.sql.exec(query, ...bindings).toArray()[0].n);
  }

  private hasRequest(email: string): boolean {
    return this.count("SELECT COUNT(*) AS n FROM access_requests WHERE email = ?", email) > 0;
  }

  private salt(): string {
    const rows = this.sql.exec("SELECT salt FROM login_salt").toArray();
    if (rows.length > 0) return String(rows[0].salt);
    const salt = secret();
    this.sql.exec("INSERT INTO login_salt (salt) VALUES (?)", salt);
    return salt;
  }

  private async ask(email: string, ip: string, listed: boolean, proof: string) {
    const salt = this.salt();
    const [ticket, code] = [secret(), newCode()];
    const [visitor, address, ticketHash, codeHash, proofHash] = await Promise.all([`${salt}|${visitorNetwork(ip)}`, `${salt}|${email}`, ticket, `${ticket}|${code}`, proof].map(sha256Hex));

    const now = Date.now();
    this.sql.exec("DELETE FROM login_asks WHERE at <= ?", now - DAY);
    this.sql.exec("DELETE FROM login_codes WHERE expires <= ?", now);
    this.sql.exec("DELETE FROM login_sessions WHERE expires <= ?", now);
    this.sql.exec("DELETE FROM login_known WHERE expires <= ?", now);
    const mine = (since: number) => this.count("SELECT COUNT(*) AS n FROM login_asks WHERE visitor = ? AND address = ? AND at > ?", visitor, address, now - since);
    if (mine(MINUTE) >= 1) return { result: "paused" };
    if (mine(HOUR) >= MAX_CODES_VISITOR_ADDRESS_HOUR) return { result: "limited" };
    if (this.count("SELECT COUNT(*) AS n FROM login_asks WHERE visitor = ?", visitor) >= MAX_CODES_VISITOR_DAY) return { result: "limited" };
    if (this.count("SELECT COUNT(*) AS n FROM login_asks WHERE address = ? AND at > ?", address, now - HOUR) >= MAX_CODES_ADDRESS_HOUR) return { result: "limited" };

    // The day's share is taken before anyone looks whether the address has access: else the limit would show it.
    const share = this.count("SELECT COUNT(*) AS n FROM login_known WHERE proof = ? AND email = ?", proofHash, email) > 0 ? "known" : "all";
    const full = this.count("SELECT COUNT(*) AS n FROM login_asks WHERE share = ?", share) >= MAX_MAILS_DAY;
    // an address without access gets the same answer and a code that never works
    const real = listed || this.hasRequest(email);
    this.sql.exec("INSERT INTO login_asks (at, visitor, address, share) VALUES (?, ?, ?, ?)", now, visitor, address, share);
    this.sql.exec("INSERT INTO login_codes (ticket, email, code, real, expires) VALUES (?, ?, ?, ?, ?)", ticketHash, email, codeHash, real ? 1 : 0, now + CODE_S * 1000);
    return { result: "sent", ticket, code, mail: real && !full, full };
  }

  private pending(ticketHash: string) {
    const rows = this.sql.exec("SELECT email FROM login_codes WHERE ticket = ? AND expires > ? AND tries < ?", ticketHash, Date.now(), MAX_TRIES).toArray();
    return { email: rows.length === 1 ? String(rows[0].email) : null };
  }

  /** `proof` and `earlier`: what this browser holds from an earlier sign-in. */
  private async try(ticket: string, code: string, proof: string, earlier: string) {
    const [session, known] = [secret(), secret()];
    const [ticketHash, codeHash, sessionHash, knownHash, proofHash, earlierHash] = await Promise.all([ticket, `${ticket}|${code}`, session, known, proof, earlier].map(sha256Hex));

    const now = Date.now();
    const [row] = this.sql.exec("UPDATE login_codes SET tries = tries + 1 WHERE ticket = ? AND expires > ? AND tries < ? RETURNING email, code, real, tries", ticketHash, now, MAX_TRIES).toArray();
    if (row === undefined) return { result: "over" };
    const email = String(row.email);
    if (!sameHash(String(row.code), codeHash) || Number(row.real) !== 1) return { result: Number(row.tries) >= MAX_TRIES ? "over" : "wrong", email };
    this.sql.exec("DELETE FROM login_codes WHERE ticket = ?", ticketHash);
    this.sql.exec("DELETE FROM login_sessions WHERE session = ?", earlierHash);
    this.sql.exec("DELETE FROM login_known WHERE proof = ?", proofHash);
    this.sql.exec("INSERT INTO login_sessions (session, email, expires) VALUES (?, ?, ?)", sessionHash, email, now + SESSION_S * 1000);
    this.sql.exec("INSERT INTO login_known (proof, email, expires) VALUES (?, ?, ?)", knownHash, email, now + KNOWN_S * 1000);
    return { result: "in", session, known, email };
  }

  private session(sessionHash: string) {
    const rows = this.sql.exec("SELECT email FROM login_sessions WHERE session = ? AND expires > ?", sessionHash, Date.now()).toArray();
    if (rows.length !== 1) return { email: null, requested: false };
    const email = String(rows[0].email);
    return { email, requested: this.hasRequest(email) };
  }
}

/** One call to the store: its answer, or `null` when there is none. */
async function step(env: FreeLoginEnv, path: string, body: Record<string, unknown>): Promise<Record<string, unknown> | null> {
  try {
    const res = await env.ACCESS_REQUESTS.get(env.ACCESS_REQUESTS.idFromName("global")).fetch(`https://access-requests${path}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    return res.ok ? ((await res.json()) as Record<string, unknown>) : null;
  } catch {
    console.error("sign-in: store unavailable");
    return null;
  }
}

export type Asked = { result: "sent"; ticket: string; code: string; mail: boolean } | { result: "paused" | "limited" | "failed" };

/** Makes a code for `email`. `mail` is false when nothing may be sent; the visitor is not told. */
export async function askCode(env: FreeLoginEnv, email: string, ip: string, listed: boolean, known: string | undefined): Promise<Asked> {
  const answer = await step(env, "/login/ask", { email, ip, listed, known });
  if (answer?.result === "paused" || answer?.result === "limited") return { result: answer.result };
  if (answer?.result !== "sent" || typeof answer.ticket !== "string" || typeof answer.code !== "string") return { result: "failed" };
  if (answer.full === true) console.error("sign-in: today's mail limit is reached");
  return { result: "sent", ticket: answer.ticket, code: answer.code, mail: answer.mail === true };
}

/** The address an open code was asked for, for the browser that holds its ticket. */
export async function pendingEmail(env: FreeLoginEnv, ticket: string | undefined): Promise<string | null> {
  if (ticket === undefined || !SECRET.test(ticket)) return null;
  const answer = await step(env, "/login/pending", { ticket });
  return typeof answer?.email === "string" ? answer.email : null;
}

export type Tried = { result: "in"; session: string; known: string } | { result: "wrong"; email: string } | { result: "over" | "failed" };

/** `held`: the cookies of an earlier sign-in in this browser; that session ends with the new one. */
export async function tryCode(env: FreeLoginEnv, ticket: string | undefined, code: string, held: { session?: string; known?: string }): Promise<Tried> {
  if (ticket === undefined || !SECRET.test(ticket) || !CODE.test(code)) return { result: "over" };
  const answer = await step(env, "/login/try", { ticket, code, ...held });
  if (answer?.result === "in" && typeof answer.session === "string" && typeof answer.known === "string") return { result: "in", session: answer.session, known: answer.known };
  if (answer?.result === "wrong" && typeof answer.email === "string") return { result: "wrong", email: answer.email };
  return { result: answer?.result === "over" ? "over" : "failed" };
}

/** Who a session belongs to and whether they still have a request; `null`: no such session; "failed": the store did not answer. */
export async function sessionOf(env: FreeLoginEnv, session: string): Promise<{ email: string; requested: boolean } | null | "failed"> {
  if (!SECRET.test(session)) return null;
  const answer = await step(env, "/login/session", { session });
  if (answer === null) return "failed";
  return typeof answer.email === "string" ? { email: answer.email, requested: answer.requested === true } : null;
}

/** False when the store did not confirm it: the session may still count, so the browser keeps its cookie. */
export async function endSession(env: FreeLoginEnv, session: string | undefined): Promise<boolean> {
  return session === undefined || !SECRET.test(session) || (await step(env, "/login/end", { session }))?.ended === true;
}

const COOKIE = "Path=/; Secure; SameSite=Lax";

export function startCookies(headers: Headers, session: string, known: string): void {
  headers.append("set-cookie", `${SESSION_COOKIE}=${session}; Max-Age=${SESSION_S}; HttpOnly; ${COOKIE}`);
  headers.append("set-cookie", `${KNOWN_COOKIE}=${known}; Max-Age=${KNOWN_S}; Path=/signin; Secure; HttpOnly; SameSite=Strict`);
  markFree(headers, true);
}

/** Sets or clears the cookie that tells the page which API is its own. */
export function markFree(headers: Headers, free: boolean): void {
  headers.append("set-cookie", `${FREE_COOKIE}=${free ? "1" : ""}; Max-Age=${free ? SESSION_S : 0}; ${COOKIE}`);
}

export function clearCookies(headers: Headers): void {
  headers.append("set-cookie", `${SESSION_COOKIE}=; Max-Age=0; HttpOnly; ${COOKIE}`);
  markFree(headers, false);
}
