// Requests for access from the public pricing page (pricing page spec 4): who asks for which version,
// their situation and how they heard of the site. One row for each email and version.
//
// Stored: email, version, situation, source and the UTC day. The visitor's network address is never
// stored: for the daily limit the day's rows hold a SHA-256 of it (of an IPv6 address, its /64) under
// a salt that is random per day, and the first request of a later day deletes both. No log line names
// an email address. Of a form stopped by the hidden field (pricing.ts) only a count for the day is kept.
//
// This module must load in plain Node (unit tests): Workers types are used as ambient types only
// and nothing is imported from `cloudflare:*`.

import { LoginTables } from "./freeLogin";
import { isBareAddress, jsonError, jsonResponse } from "./share";
import { sha256Hex, visitorNetwork } from "./tickerRequests";

export const VERSIONS = { free: "Free", y20: "$20 a year", y100: "$100 a year" } as const;
export const SITUATIONS = {
  new: "I am choosing investments for a new account",
  change: "I want to change how an account I already have is invested",
  several: "I have several accounts and want to see them as one portfolio",
  retired: "I am near or in retirement",
  other: "Something else",
} as const;
export const SOURCES = { friend: "A friend or family member", email: "Email", search: "A search", post: "A post", other: "Other" } as const;

export type AccessRequest = { email: string; version: keyof typeof VERSIONS; situation: keyof typeof SITUATIONS; source: keyof typeof SOURCES };
export type AccessRequestRow = AccessRequest & { id: number; day: string };
/** Forms stopped by the hidden field: how many, and the last day (`null`: none yet). */
export type Trapped = { count: number; last: string | null };
export type RecordResult = "new" | "repeat" | "limited" | "failed";

export const MAX_REQUESTS_PER_VISITOR_DAY = 20;
export const MAX_REQUESTS_PER_DAY = 200;
/** The day's count of stopped forms ends here, so a robot cannot make the store write without end. */
const MAX_TRAPPED_PER_DAY = 1000;
const RESULTS: ReadonlySet<unknown> = new Set(["new", "repeat", "limited"]);

const isKey = <T extends object>(options: T, value: unknown): value is keyof T => typeof value === "string" && Object.hasOwn(options, value);

function checked(email: unknown, version: unknown, situation: unknown, source: unknown): AccessRequest | null {
  const address = typeof email === "string" ? email.trim().toLowerCase() : "";
  if (!isBareAddress(address) || !isKey(VERSIONS, version) || !isKey(SITUATIONS, situation) || !isKey(SOURCES, source)) return null;
  return { email: address, version, situation, source };
}

/** The request a form holds, or `null` when a field is missing, sent twice or not one of its answers. */
export function parseAccessRequest(form: URLSearchParams): AccessRequest | null {
  const one = (name: string) => (form.getAll(name).length === 1 ? form.get(name) : null);
  return checked(one("email"), one("version"), one("situation"), one("source"));
}

const storeOf = (namespace: DurableObjectNamespace) => namespace.get(namespace.idFromName("global"));
const post = (body: unknown) => ({ method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

export async function recordAccessRequest(namespace: DurableObjectNamespace, ip: string, request: AccessRequest): Promise<RecordResult> {
  try {
    const res = await storeOf(namespace).fetch("https://access-requests/record", post({ ip, ...request }));
    if (!res.ok) return "failed";
    const { result } = (await res.json()) as { result?: unknown };
    return RESULTS.has(result) ? (result as RecordResult) : "failed";
  } catch {
    console.error("access requests: store unavailable");
    return "failed";
  }
}

/** Counts one form stopped by the hidden field. A failure is logged and changes nothing for the sender. */
export async function countTrapped(namespace: DurableObjectNamespace): Promise<void> {
  try {
    const res = await storeOf(namespace).fetch("https://access-requests/trapped", post({}));
    if (!res.ok) console.error("access requests: a stopped form was not counted");
  } catch {
    console.error("access requests: store unavailable");
  }
}

/** Every request, newest first, and the count of stopped forms, or `null` when the store cannot be read. */
export async function listAccessRequests(namespace: DurableObjectNamespace): Promise<{ rows: AccessRequestRow[]; trapped: Trapped } | null> {
  try {
    const res = await storeOf(namespace).fetch("https://access-requests/list");
    return res.ok ? ((await res.json()) as { rows: AccessRequestRow[]; trapped: Trapped }) : null;
  } catch {
    console.error("access requests: store unavailable");
    return null;
  }
}

/** Deletes every request of the person behind request `id` and ends their sessions; `true` once that is done. */
export async function deleteAccessRequest(namespace: DurableObjectNamespace, id: number): Promise<boolean> {
  try {
    const res = await storeOf(namespace).fetch("https://access-requests/delete", post({ id }));
    return res.ok && ((await res.json()) as { deleted?: unknown }).deleted === true;
  } catch {
    console.error("access requests: store unavailable");
    return false;
  }
}

/**
 * The one global store of access requests (SQLite-backed Durable Object, addressed by the name
 * "global"). The check-and-write runs without an `await`, so two simultaneous requests cannot
 * both take the last place of a daily limit.
 */
export class AccessRequests {
  private readonly sql: SqlStorage;
  private readonly login: LoginTables;

  constructor(state: DurableObjectState, _env: unknown) {
    this.sql = state.storage.sql;
    this.sql.exec(
      "CREATE TABLE IF NOT EXISTS access_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL, version TEXT NOT NULL, situation TEXT NOT NULL, source TEXT NOT NULL, day TEXT NOT NULL, UNIQUE (email, version))",
    );
    this.sql.exec("CREATE TABLE IF NOT EXISTS visits (day TEXT NOT NULL, visitor TEXT NOT NULL)");
    this.sql.exec("CREATE TABLE IF NOT EXISTS day_salt (day TEXT PRIMARY KEY, salt TEXT NOT NULL)");
    this.sql.exec("CREATE TABLE IF NOT EXISTS trapped (day TEXT PRIMARY KEY, n INTEGER NOT NULL)");
    this.login = new LoginTables(this.sql);
  }

  async fetch(request: Request): Promise<Response> {
    const { pathname } = new URL(request.url);
    if (request.method === "GET" && pathname === "/list") return jsonResponse(200, { rows: this.list(), trapped: this.trapped() });
    if (request.method === "POST" && pathname === "/trapped") {
      this.sql.exec("INSERT INTO trapped (day, n) VALUES (?, 1) ON CONFLICT (day) DO UPDATE SET n = n + 1 WHERE n < ?", new Date().toISOString().slice(0, 10), MAX_TRAPPED_PER_DAY);
      return jsonResponse(200, {});
    }
    if (request.method !== "POST" || (pathname !== "/record" && pathname !== "/delete" && !pathname.startsWith("/login/"))) return jsonError(404, "not_found", "No such path");
    let body: unknown;
    try {
      body = await request.json();
    } catch {
      return jsonError(400, "invalid_request", "The body is not JSON");
    }
    const fields = (typeof body === "object" && body !== null ? body : {}) as Record<string, unknown>;
    if (pathname.startsWith("/login/")) return this.login.handle(pathname, fields);
    const { id, ip, email, version, situation, source } = fields;
    if (pathname === "/delete") {
      if (!Number.isSafeInteger(id)) return jsonError(400, "invalid_request", "id is required");
      return jsonResponse(200, { deleted: this.remove(id as number) });
    }
    const wanted = checked(email, version, situation, source);
    if (wanted === null || typeof ip !== "string" || ip.length === 0 || ip.length > 45) return jsonError(400, "invalid_request", "A request and an ip are required");
    const day = new Date().toISOString().slice(0, 10);
    const visitor = await sha256Hex(`${this.saltFor(day)}|${visitorNetwork(ip)}`);
    return jsonResponse(200, { result: this.record(day, visitor, wanted) });
  }

  private saltFor(day: string): string {
    const rows = this.sql.exec("SELECT salt FROM day_salt WHERE day = ?", day).toArray();
    if (rows.length > 0) return String(rows[0].salt);
    const salt = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
    this.sql.exec("INSERT INTO day_salt (day, salt) VALUES (?, ?)", day, salt);
    return salt;
  }

  private record(day: string, visitor: string, r: AccessRequest): RecordResult {
    this.sql.exec("DELETE FROM visits WHERE day < ?", day);
    this.sql.exec("DELETE FROM day_salt WHERE day < ?", day);
    const count = (query: string, ...bindings: string[]) => Number(this.sql.exec(query, ...bindings).toArray()[0].n);
    if (count("SELECT COUNT(*) AS n FROM visits WHERE day = ?", day) >= MAX_REQUESTS_PER_DAY) return "limited";
    if (count("SELECT COUNT(*) AS n FROM visits WHERE day = ? AND visitor = ?", day, visitor) >= MAX_REQUESTS_PER_VISITOR_DAY) return "limited";
    this.sql.exec("INSERT INTO visits (day, visitor) VALUES (?, ?)", day, visitor);
    const added = this.sql
      .exec("INSERT INTO access_requests (email, version, situation, source, day) VALUES (?, ?, ?, ?, ?) ON CONFLICT (email, version) DO NOTHING RETURNING id", r.email, r.version, r.situation, r.source, day)
      .toArray();
    return added.length === 1 ? "new" : "repeat";
  }

  private remove(id: number): boolean {
    const [row] = this.sql.exec("SELECT email FROM access_requests WHERE id = ?", id).toArray();
    if (row === undefined) return false;
    this.sql.exec("DELETE FROM access_requests WHERE email = ?", String(row.email));
    this.login.forget(String(row.email));
    return true;
  }

  private trapped(): Trapped {
    const [row] = this.sql.exec("SELECT COALESCE(SUM(n), 0) AS count, MAX(day) AS last FROM trapped").toArray();
    return row as unknown as Trapped;
  }

  private list(): AccessRequestRow[] {
    return this.sql.exec("SELECT id, email, version, situation, source, day FROM access_requests ORDER BY id DESC").toArray() as unknown as AccessRequestRow[];
  }
}
