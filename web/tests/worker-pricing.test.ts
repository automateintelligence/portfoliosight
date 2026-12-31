import { createHmac, timingSafeEqual as nodeTimingSafeEqual } from "node:crypto";
import initSqlJs, { type Database, type SqlValue } from "sql.js";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { parseAccessRequest } from "../worker/accessRequests";
import { isOpenRoute } from "../worker/pricing";

// The public pricing page, its form, the store and the owner's list (pricing page spec). Every call
// goes through the Worker with the tester login on; the store runs against a real SQLite (sql.js).
const SITE = "https://portfoliosight.ai";
const POST_URL = `${SITE}/request-access`;
const GATE = "unit-test-gate-value";
const ADMIN = "a".repeat(16) + "unit-test-admin-secret-value-0123456789";
const IP = "203.0.113.9";
const DAY1 = "2026-12-29T12:00:00Z";
const DAY2 = "2026-12-30T00:00:05Z";
const OWNER = "owner@example.org";
const GOOD = { email: "ann@example.com", version: "y20", situation: "new", source: "friend" };
const admin = { cookie: `ps_admin=${createHmac("sha256", ADMIN).update("ps_admin").digest("hex")}` };

let logs: string[] = [];
let mails: { to: string; replyTo: string; text: string; headers?: Record<string, string> }[] = [];
let mailStatus = 202;

beforeEach(() => {
  logs = [];
  mails = [];
  mailStatus = 202;
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(DAY1) });
  for (const level of ["log", "warn", "error"] as const) vi.spyOn(console, level).mockImplementation((...args) => void logs.push(args.join(" ")));
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const mail = JSON.parse(String(init.body)) as { personalizations: { to: { email: string }[] }[]; reply_to: { email: string }; content: { value: string }[]; subject: string; headers?: Record<string, string> };
    expect(url).toBe("https://api.mailchannels.net/tx/v1/send");
    mails.push({ headers: mail.headers, replyTo: mail.reply_to.email, to: mail.personalizations[0].to[0].email, text: [mail.subject, ...mail.content.map((c) => c.value)].join("\n") });
    return new Response(null, { status: mailStatus });
  });
  Object.defineProperty(crypto.subtle, "timingSafeEqual", {
    configurable: true,
    writable: true,
    value: (a: Uint8Array, b: Uint8Array) => nodeTimingSafeEqual(Buffer.from(a as Uint8Array), Buffer.from(b as Uint8Array)),
  });
});
afterEach(() => {
  expect(logs.filter((line) => line.includes("@")), "no log line names an address").toEqual([]);
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

type Worker = { fetch(request: Request, env: unknown, ctx: unknown): Promise<Response> };
type Store = new (state: unknown, env: unknown) => { fetch(request: Request): Promise<Response> };

/** `login`: the gate lets every request through (the preview is off), as after a sign-in; else the tester login is on. */
async function setUp({ login = false, down = false } = {}) {
  const SQL = await initSqlJs();
  const db: Database = new SQL.Database();
  const exec = (query: string, ...bindings: unknown[]) => {
    const statement = db.prepare(query);
    const rows: Record<string, unknown>[] = [];
    try {
      statement.bind(bindings as SqlValue[]);
      while (statement.step()) rows.push(statement.getAsObject());
    } finally {
      statement.free();
    }
    return { toArray: () => rows };
  };
  vi.resetModules();
  const mod = (await import("../worker/index")) as unknown as { default: Worker; AccessRequests: Store };
  const store = new mod.AccessRequests({ storage: { sql: { exec } } }, {});
  const touched: string[] = [];
  const forbidden = (name: string) => async () => {
    touched.push(name);
    return new Response("secret");
  };
  const env = {
    PS_GATE_SECRET: GATE,
    PS_ADMIN_SECRET: ADMIN,
    PS_PRIVATE_PREVIEW: "0",
    PS_LOGIN: login ? "off" : "access",
    PS_ACCESS_TEAM_DOMAIN: "https://unit.cloudflareaccess.com",
    PS_ACCESS_AUD: "aud",
    API_ORIGIN: "https://api.portfoliosight.ai",
    MAILCHANNELS_API_KEY: "key",
    MAILCHANNELS_DKIM_PRIVATE_KEY: "dkim",
    SHARE_FROM: "site@example.org",
    SHARE_REPLY_TO: OWNER,
    DATA: { get: forbidden("r2"), head: forbidden("r2") },
    ASSETS: { fetch: forbidden("assets") },
    ACCESS_REQUESTS: {
      idFromName: (name: string) => ({ name }),
      get: () => ({
        fetch: async (input: string, init?: RequestInit) => {
          touched.push("store");
          if (down) throw new Error("object unavailable for ann@example.com");
          return store.fetch(new Request(input, init));
        },
      }),
    },
  };
  const waits: Promise<unknown>[] = [];
  const ctx = { waitUntil: (p: Promise<unknown>) => void waits.push(p) };
  const call = async (path: string, init: RequestInit = {}) => {
    const res = await mod.default.fetch(new Request(path.startsWith("http") ? path : SITE + path, { redirect: "manual", ...init }), env, ctx);
    await Promise.all(waits.splice(0));
    return res;
  };
  const send = (fields: Record<string, string> | string = GOOD, headers: Record<string, string | null> = {}) => {
    const h = new Headers({ origin: SITE, "content-type": "application/x-www-form-urlencoded", "cf-connecting-ip": IP });
    for (const [name, value] of Object.entries(headers)) {
      if (value === null) h.delete(name);
      else h.set(name, value);
    }
    return call(POST_URL, { method: "POST", headers: h, body: typeof fields === "string" ? fields : new URLSearchParams(fields).toString() });
  };
  const rows = () => exec("SELECT email, version, situation, source, day FROM access_requests ORDER BY id").toArray();
  const dump = () => ["access_requests", "visits", "day_salt", "trapped"].map((t) => JSON.stringify(exec(`SELECT * FROM ${t}`).toArray())).join("\n");
  /** The hidden field's name, read from the page as a robot does. */
  const trap = async () => /class="trap".* name="([^"]+)"/.exec(await (await call("/pricing")).text())![1];
  return { call, send, rows, dump, touched, trap };
}

describe("parseAccessRequest", () => {
  const parse = (fields: Record<string, string>) => parseAccessRequest(new URLSearchParams(fields));
  it("takes one address in any case, with spaces around it, and the listed answers only", () => {
    expect(parse({ ...GOOD, email: " Ann@Example.COM " })).toEqual(GOOD);
    for (const bad of [{ email: "ann" }, { email: "a@b.c, d@e.f" }, { email: "Ann <ann@example.com>" }, { version: "y50" }, { version: "toString" }, { situation: "" }, { source: "<b>" }]) {
      expect(parse({ ...GOOD, ...bad }), JSON.stringify(bad)).toBeNull();
    }
    for (const name of Object.keys(GOOD)) {
      const form = new URLSearchParams(GOOD);
      form.append(name, form.get(name)!);
      expect(parseAccessRequest(form), `${name} twice`).toBeNull();
      form.delete(name);
      expect(parseAccessRequest(form), `${name} missing`).toBeNull();
    }
  });
});

describe("the open door", () => {
  it("is two exact routes", () => {
    expect([isOpenRoute("GET", "/pricing"), isOpenRoute("HEAD", "/pricing"), isOpenRoute("POST", "/request-access")]).toEqual([true, true, true]);
    expect([isOpenRoute("POST", "/pricing"), isOpenRoute("GET", "/request-access")]).toEqual([false, false]);
  });

  it("nothing else answers without a login (M1)", async () => {
    const m = await setUp();
    const closed: [string, string][] = [
      ...["/index.html", "/pricing/", "/PRICING", "/pricing/x", "/pricing%2F", "/%70ricing", "/pricing/../api/presets", "/pricing.html", "//pricing", "/assets/x.js", "/api/presets", "/request-access", "/admin/requests", "/admin/requests.csv"].map((p): [string, string] => ["GET", p]),
      ...["/pricing", "/request-access/", "/api/access-requests", "/api/share", "/api/tensors", "/admin/requests/delete"].map((p): [string, string] => ["POST", p]),
    ];
    for (const [method, path] of closed) {
      const res = await m.call(SITE + path, { method, headers: { origin: SITE, ...admin } });
      expect([401, 403], `${method} ${path}`).toContain(res.status);
      expect(await res.text(), `${method} ${path}`).not.toContain("secret");
    }
    expect(m.touched).toEqual([]);
  });
});

describe("the page", () => {
  it("shows the three versions and the form without a login, a script or a file of the app", async () => {
    const m = await setUp();
    const res = await m.call("/pricing");
    expect(res.status).toBe(200);
    expect(Object.fromEntries(res.headers)).toMatchObject({
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
      "referrer-policy": "same-origin",
      "x-content-type-options": "nosniff",
    });
    const html = await res.text();
    for (const text of ["Free", "$20 a year", "$100 a year", "In testing now", "Everything with the $20 plan, plus:", "Historical math, not investment advice.", "Asking costs nothing and is not an order."]) expect(html).toContain(text);
    const states = [...html.matchAll(/<h2>([^<]+)<\/h2>\n<p class="state">([^<]+)<\/p>/g)].map(([, plan, state]) => [plan, state]);
    expect(states).toEqual([["Free", "In testing now"], ["$20 a year", "Available in some areas."], ["$100 a year", "Available upon request."]]);
    expect(html).not.toMatch(/not built|may change/);
    expect(html, "the logo beside the name").toMatch(/<h1><a class="home" href="\/"><svg [^]*<\/svg>PortfolioSight<\/a><\/h1>/);
    expect(html).toContain('<a href="/">Back to the main page</a>');
    expect(html).not.toMatch(/<script|\/assets\/|\bbuy\b/i);
    expect(m.touched).toEqual([]);
  });

  it("chooses the version of the button pressed, and never repeats an unknown one", async () => {
    const m = await setUp();
    const chosen = async (query: string) => /name="version" value="(\w+)" required checked/.exec(await (await m.call(`/pricing${query}`)).text())?.[1];
    expect([await chosen(""), await chosen("?version=y20"), await chosen("?version=y100"), await chosen("?version=zzqq")]).toEqual(["free", "y20", "y100", "free"]);
    expect(await (await m.call("/pricing?version=zzqq")).text()).not.toContain("zzqq");
  });
});

describe("the form", () => {
  it("saves a request and answers with a redirect to the thanks", async () => {
    const m = await setUp();
    const res = await m.send({ ...GOOD, email: "Ann@Example.com" });
    expect([res.status, res.headers.get("location")]).toEqual([303, "/pricing?sent=1#request"]);
    expect(m.rows()).toEqual([{ ...GOOD, day: "2026-12-29" }]);
    expect(await (await m.call("/pricing?sent=1")).text()).toContain("Thank you. We read every request and will write to you.");
    expect(m.dump()).not.toContain(IP);
  });

  it("counts a person once for each version, and answers the same each time", async () => {
    const m = await setUp();
    const answers = [await m.send(), await m.send({ ...GOOD, source: "post" }), await m.send({ ...GOOD, version: "y100" })];
    expect(new Set(await Promise.all(answers.map(async (r) => JSON.stringify([r.status, [...r.headers], await r.text()])))).size).toBe(1);
    expect(m.rows().map((r) => [r.version, r.source])).toEqual([["y20", "friend"], ["y100", "friend"]]);
  });

  it("emails the owner once for a new request, to be answered to the person; a failed email loses nothing", async () => {
    const m = await setUp();
    await m.send();
    await m.send();
    expect(mails).toHaveLength(1);
    expect(mails[0].to).toBe(OWNER);
    for (const text of ["$20 a year", "I am choosing investments for a new account", "A friend or family member", `${SITE}/admin/requests`]) expect(mails[0].text).toContain(text);
    expect(mails[0].text).not.toContain("ann@");
    expect(mails[0].replyTo, "the support desk greets and answers the person").toBe("ann@example.com");
    expect(mails[0].headers, "the support desk may confirm it").toBeUndefined();
    mailStatus = 500;
    expect((await m.send({ ...GOOD, email: "bob@example.com" })).status).toBe(303);
    expect(m.rows()).toHaveLength(2);
  });

  it("stores nothing from a robot that fills the hidden field, and thanks it", async () => {
    const m = await setUp();
    const answer = async (res: Response) => [res.status, [...res.headers], await res.text()];
    const robot = await answer(await m.send({ ...GOOD, [await m.trap()]: "https://spam.example" }));
    expect([m.rows(), mails]).toEqual([[], []]);
    expect(m.dump()).not.toMatch(/ann@|spam|203\.0/);
    expect(robot, "the same answer as to a person while free access by code is off; with it on, a person goes on to the code").toEqual(await answer(await m.send()));
    expect(m.rows()).toHaveLength(1);
  });

  it("answers the robot the same when the store is down", async () => {
    const m = await setUp({ down: true });
    const res = await m.send({ ...GOOD, [await m.trap()]: "x" });
    expect([res.status, res.headers.get("location")]).toEqual([303, "/pricing?sent=1#request"]);
  });

  it("gives the hidden field a name and a label that no autofill takes for a detail of a person", async () => {
    const m = await setUp();
    const html = await (await m.call("/pricing")).text();
    const [, label, id, name] = /<div class="trap"[^>]*><label for="[^"]*">([^<]*)<\/label><input id="([^"]*)" name="([^"]*)"/.exec(html)!;
    // the words by which browsers and password managers know a field
    const known = /name|mail|phone|tel|mobile|fax|addr|street|city|town|state|province|region|county|country|zip|post|company|business|org|title|job|user|login|account|pass|pin|otp|code|card|cc|cvc|cvv|exp|birth|age|sex|gender|url|web|site|home|link|search|query|message|comment|subject/i;
    for (const text of [label, id, name]) expect(text).not.toMatch(known);
  });

  it("refuses a wrong origin, type, size or field, and gives a refused form back filled in", async () => {
    const m = await setUp();
    for (const origin of [null, "null", "https://evil.example", "https://www.portfoliosight.ai"]) expect((await m.send(GOOD, { origin })).status, String(origin)).toBe(403);
    expect((await m.send("{}", { "content-type": "application/json" })).status).toBe(415);
    expect((await m.send({ ...GOOD, email: `${"a".repeat(2100)}@example.com` })).status).toBe(413);
    const res = await m.send({ ...GOOD, email: '"><b>x' });
    const html = await res.text();
    expect(res.status).toBe(400);
    expect(html).toContain("Please check your email address");
    expect(html).toContain("&quot;&gt;&lt;b&gt;x");
    expect(html).not.toContain("<b>");
    expect(html).toMatch(/value="y20" required checked/);
    expect(html).toMatch(/value="friend" required checked/);
    expect(m.touched).toEqual([]);
  });

  it("takes 20 requests a day from one network and 200 from everyone, and forgets the network the next day", async () => {
    const m = await setUp();
    const from = (ip: string, n: number) => m.send({ ...GOOD, email: `p${n}@example.com` }, { "cf-connecting-ip": ip });
    for (let i = 0; i < 20; i++) expect((await from(`2001:db8:1:2::${i + 1}`, i)).status).toBe(303);
    const more = await from("2001:db8:1:2:ffff::9", 20);
    expect(more.status).toBe(429);
    expect(await more.text()).toContain("You have sent 20 requests today, or we have reached today's limit. This one was not saved. Please try again tomorrow.");
    for (let i = 20; i < 200; i++) expect((await from(`198.51.${i}.1`, i)).status).toBe(303);
    expect((await from("198.18.0.1", 200)).status).toBe(429);
    expect(m.rows()).toHaveLength(200);
    const salt = /"salt":"(\w+)"/.exec(m.dump())![1];
    vi.setSystemTime(new Date(DAY2));
    expect((await from("2001:db8:1:2::1", 201)).status).toBe(303);
    expect(m.dump()).not.toContain(salt);
    expect(m.dump().match(/"visitor"/g)).toHaveLength(1);
  });

  it("says so when the request was not saved (F1)", async () => {
    const m = await setUp({ down: true });
    const res = await m.send();
    expect(res.status).toBe(503);
    expect(await res.text()).toContain("Your request was not saved. Please try again later.");
    expect(mails).toEqual([]);
  });
});

describe("the owner's list", () => {
  it("is not found for a signed-in person who is not the admin, and the store is not asked", async () => {
    const m = await setUp({ login: true });
    // from the link in the email the browser leaves the cookie out: the page asks again from the site itself
    const linked = await m.call("/admin/requests", { headers: { "sec-fetch-site": "cross-site" } });
    expect([linked.status, m.touched]).toEqual([200, []]);
    expect(await linked.text()).toContain('http-equiv="refresh" content="0;url=/admin/requests"');
    for (const path of ["/admin/requests.csv", "/admin/requests/delete"]) expect((await m.call(path, { headers: { "sec-fetch-site": "cross-site" } })).status, path).toBe(404);
    for (const [method, path] of [["GET", "/admin/requests"], ["GET", "/admin/requests.csv"], ["POST", "/admin/requests/delete"]]) {
      expect((await m.call(path, { method, headers: { origin: SITE, cookie: "ps_admin=wrong" } })).status, path).toBe(404);
    }
    expect(m.touched).toEqual([]);
  });

  it("shows the counts and every request, gives a CSV no spreadsheet runs, and deletes a row", async () => {
    const m = await setUp({ login: true });
    await m.send();
    await m.send({ ...GOOD, email: "=cmd@example.com", source: "post" });
    const html = await (await m.call("/admin/requests", { headers: admin })).text();
    expect(html).toContain('<tr><th scope="row">$20 a year</th><td>2</td><td>1</td><td>0</td><td>0</td><td>1</td><td>0</td></tr>');
    expect(html).toContain("ann@example.com");
    const csv = await m.call("/admin/requests.csv", { headers: admin });
    expect(csv.headers.get("content-disposition")).toContain("attachment");
    expect(csv.headers.get("cache-control")).toBe("no-store");
    const lines = (await csv.text()).trim().split("\r\n");
    expect(lines[0]).toBe("day,version,situation,source,email");
    expect(lines[1]).toBe('"2026-12-29","$20 a year","I am choosing investments for a new account","A post","\'=cmd@example.com"');
    const id = /name="id" value="(\d+)"/.exec(html)![1];
    const remove = (origin: string) => m.call("/admin/requests/delete", { method: "POST", headers: { ...admin, origin, "content-type": "application/x-www-form-urlencoded" }, body: `id=${id}` });
    expect((await remove("https://evil.example")).status).toBe(403);
    expect(m.rows()).toHaveLength(2);
    const done = await remove(SITE);
    expect([done.status, done.headers.get("location")]).toEqual([303, "/admin/requests"]);
    expect(m.rows().map((r) => r.email)).toEqual(["ann@example.com"]);
    expect((await m.call("/admin/requests/delete", { headers: admin })).status).toBe(404);
  });

  it("counts what the hidden field stopped, with the last day, at most 1000 a day", async () => {
    const m = await setUp({ login: true });
    const list = async () => (await m.call("/admin/requests", { headers: admin })).text();
    expect(await list()).toContain("Stopped by the hidden field: 0.");
    const robot = { ...GOOD, [await m.trap()]: "x" };
    await m.send(robot);
    await m.send(robot);
    expect(await list()).toContain("Stopped by the hidden field: 2, the last on 2026-12-29.");
    for (let i = 0; i < 1000; i++) await m.send(robot);
    expect(await list()).toContain("Stopped by the hidden field: 1000, the last on 2026-12-29.");
    vi.setSystemTime(new Date(DAY2));
    await m.send(robot);
    expect(await list()).toContain("Stopped by the hidden field: 1001, the last on 2026-12-30.");
    expect((await m.send()).status, "robots do not use up the day's requests").toBe(303);
    expect(m.rows()).toHaveLength(1);
  });

  it("says so when the list cannot be read", async () => {
    const m = await setUp({ login: true, down: true });
    expect((await m.call("/admin/requests", { headers: admin })).status).toBe(503);
  });
});
