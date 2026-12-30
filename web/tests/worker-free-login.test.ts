import { createHmac, createSign, generateKeyPairSync, timingSafeEqual as nodeTimingSafeEqual } from "node:crypto";
import initSqlJs, { type Database, type SqlValue } from "sql.js";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The sign-in with a mailed code (free login spec). Every call goes through the Worker with Cloudflare's
// login on; the store runs against a real SQLite (sql.js) and each mail is caught.
const SITE = "https://portfoliosight.ai";
const NOW = "2026-12-30T12:00:00Z";
const ADMIN = "a".repeat(16) + "unit-test-admin-secret-value-0123456789";
const adminCookie = `ps_admin=${createHmac("sha256", ADMIN).update("ps_admin").digest("hex")}`;
const ANN = "ann@example.com";
const TESTER = "tess@example.org";
const FULL = "fay@example.org";
const NOBODY = "nobody@example.net";
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const ISSUER = "https://unit.cloudflareaccess.com";
const keys = generateKeyPairSync("rsa", { modulusLength: 2048 });
const b64 = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64url");
const assertion = () => {
  const input = `${b64({ alg: "RS256", kid: "k" })}.${b64({ iss: ISSUER, aud: "aud", exp: Math.floor(Date.now() / 1000) + 3600, email: TESTER })}`;
  return `${input}.${createSign("RSA-SHA256").update(input).sign(keys.privateKey, "base64url")}`;
};

let logs: string[] = [];
let mails: { to: string; subject: string; text: string }[] = [];
let mailStatus = 202;

beforeEach(() => {
  logs = [];
  mails = [];
  mailStatus = 202;
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(NOW) });
  for (const level of ["log", "warn", "error"] as const) vi.spyOn(console, level).mockImplementation((...args) => void logs.push(args.join(" ")));
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (url === `${ISSUER}/cdn-cgi/access/certs`) return Response.json({ keys: [{ ...keys.publicKey.export({ format: "jwk" }), kid: "k", alg: "RS256" }] });
    if (url.startsWith("https://api.portfoliosight.ai/")) return Response.json({ origin: url, tier: new Headers(init.headers).get("x-ps-tier") }, { headers: { "cache-control": "public, max-age=60" } });
    expect(url).toBe("https://api.mailchannels.net/tx/v1/send");
    const mail = JSON.parse(String(init.body)) as { personalizations: { to: { email: string }[] }[]; content: { value: string }[]; subject: string };
    mails.push({ to: mail.personalizations[0].to[0].email, subject: mail.subject, text: mail.content[0].value });
    return new Response(null, { status: mailStatus });
  });
  Object.defineProperty(crypto.subtle, "timingSafeEqual", { configurable: true, writable: true, value: (a: Uint8Array, b: Uint8Array) => nodeTimingSafeEqual(Buffer.from(a), Buffer.from(b)) });
});
afterEach(() => {
  expect(logs.filter((line) => /@|\d{6}|[0-9a-f]{32}/.test(line)), "no log line names an address, code or secret").toEqual([]);
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

type Worker = { fetch(request: Request, env: unknown, ctx: unknown): Promise<Response> };
type Store = new (state: unknown, env: unknown) => { fetch(request: Request): Promise<Response> };

async function setUp(vars: Record<string, string> = {}) {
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
  const state = { down: false };
  const object = (body: unknown) => ({ body: JSON.stringify(body), httpEtag: '"e"', json: async () => body });
  const env = {
    PS_GATE_SECRET: "unit-test-gate-value",
    PS_ADMIN_SECRET: ADMIN,
    PS_LOGIN: "access",
    PS_FREE_LOGIN: "on",
    PS_FULL_EMAILS: FULL,
    PS_TESTER_EMAILS: `${TESTER},@staff.example.org`,
    PS_ACCESS_TEAM_DOMAIN: ISSUER,
    PS_ACCESS_AUD: "aud",
    API_ORIGIN: "https://api.portfoliosight.ai",
    MAILCHANNELS_API_KEY: "key",
    MAILCHANNELS_DKIM_PRIVATE_KEY: "dkim",
    SHARE_FROM: "site@example.org",
    SHARE_REPLY_TO: "owner@example.org",
    DATA: { get: async (key: string) => (key.startsWith("tensors/") || key === "meta/symbols.json" ? object({ r2: key }) : null), head: async () => null },
    ASSETS: { fetch: async () => new Response("the app", { headers: { "cache-control": "public, max-age=0" } }) },
    TICKER_REQUESTS: { idFromName: () => ({}), get: () => ({ fetch: async () => Response.json([{ ticker: "SECRET" }]) }) },
    ACCESS_REQUESTS: {
      idFromName: (name: string) => ({ name }),
      get: () => ({
        fetch: async (input: string, init?: RequestInit) => {
          if (state.down) throw new Error("object unavailable");
          return store.fetch(new Request(input, init));
        },
      }),
    },
    ...vars,
  };

  /** One browser: it keeps its cookies as a real one does, and has a network address. */
  const browser = (ip: string) => {
    const jar = new Map<string, string>();
    const go = async (path: string, init: { method?: string; body?: Record<string, string>; headers?: Record<string, string> } = {}) => {
      const headers = new Headers({ "cf-connecting-ip": ip, ...(init.method === "POST" ? { origin: SITE } : {}), ...init.headers });
      const sent = [...jar].filter(([name]) => !["ps_ticket", "ps_known"].includes(name) || new URL(SITE + path).pathname.startsWith("/signin")).map(([name, value]) => `${name}=${value}`);
      if (sent.length > 0) headers.set("cookie", sent.join("; "));
      const waits: Promise<unknown>[] = [];
      const body = init.body ? new URLSearchParams(init.body) : undefined;
      const res = await mod.default.fetch(new Request(SITE + path, { method: init.method ?? "GET", headers, body, redirect: "manual" }), env, { waitUntil: (p: Promise<unknown>) => void waits.push(p) });
      await Promise.all(waits);
      for (const cookie of cookiesOf(res)) {
        const [, name, value] = /^([^=]+)=([^;]*)/.exec(cookie)!;
        if (/Max-Age=0(;|$)/.test(cookie)) jar.delete(name);
        else jar.set(name, value);
      }
      return res;
    };
    const ask = (email: string, extra: Record<string, string> = {}) => go("/signin", { method: "POST", body: { email, ...extra } });
    const enter = (code: string, extra: Record<string, string> = {}) => go("/signin/code", { method: "POST", body: { code, ...extra } });
    const signIn = async (email: string) => {
      expect((await ask(email)).status).toBe(303);
      const res = await enter(lastCode());
      expect(res.status).toBe(303);
      return res;
    };
    const request = (email: string) => go("/request-access", { method: "POST", body: { email, version: "y20", situation: "new", source: "friend" } });
    return { jar, go, ask, enter, signIn, request };
  };
  const dump = () => ["login_codes", "login_asks", "login_sessions", "login_known", "login_salt"].map((table) => JSON.stringify(exec(`SELECT * FROM ${table}`).toArray())).join("\n");
  return { browser, dump, exec, state, env };
}

/** Node has it; the Workers types do not name it. */
const cookiesOf = (res: Response) => (res.headers as unknown as { getSetCookie(): string[] }).getSetCookie();
const codeOf = (mail: { subject: string }) => /^(\d{6}) is your PortfolioSight code$/.exec(mail.subject)![1];
const lastCode = () => codeOf(mails[mails.length - 1]);
const other = (code: string) => String((Number(code) + 1) % 1_000_000).padStart(6, "0");
const later = (ms: number) => vi.setSystemTime(Date.now() + ms);
const alert = async (res: Response) => /role="alert">([^<]*)</.exec(await res.text())?.[1];
/** The cookies that sign a browser in. */
const logins = (jar: Map<string, string>) => [...jar.keys()].filter((name) => name !== "ps_known");
const app = async (res: Response) => res.status === 200 && (await res.text()) === "the app";

describe("from the form to the app (S1)", () => {
  it("thanks, mails a code to the address, and the code opens the free app", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    const sent = await b.request(" Ann@Example.com ");
    expect([sent.status, sent.headers.get("location")]).toEqual([303, "/signin?step=code&from=request"]);
    const html = await (await b.go("/signin?step=code&from=request")).text();
    expect(html).toContain("Thank you. We read every request and will write to you. You have free access now.");
    expect(html).toContain("We sent a 6-digit code to <strong>ann@example.com</strong>");
    expect(html).not.toMatch(/<script/);
    const mail = mails.find((one) => one.to === ANN)!;
    expect(mail.text).toContain("valid for 15 minutes and works once");
    expect(await app(await b.go("/"))).toBe(false);

    const res = await b.enter(` ${codeOf(mail).slice(0, 3)} ${codeOf(mail).slice(3)}`);
    expect([res.status, res.headers.get("location")]).toEqual([303, "/"]);
    const cookies = cookiesOf(res);
    expect(cookies.find((c) => c.startsWith("ps_session="))).toMatch(/^ps_session=[0-9a-f]{64}; Max-Age=2592000; HttpOnly; Path=\/; Secure; SameSite=Lax$/);
    expect(cookies.find((c) => c.startsWith("ps_free="))).toBe("ps_free=1; Max-Age=2592000; Path=/; Secure; SameSite=Lax");
    expect(await app(await b.go("/"))).toBe(true);
    expect(await (await b.go("/free/api/tier")).json()).toEqual({ tier: "public", menu_max: 30, login: "access" });
  });

  it("answers a repeated request the same way, and keeps the request when no code can be made", async () => {
    const m = await setUp();
    await m.browser("203.0.113.1").request(ANN);
    const again = await m.browser("203.0.113.2").request(ANN);
    expect(again.headers.get("location")).toBe("/signin?step=code&from=request");
    const soon = await m.browser("203.0.113.2").request(ANN);
    expect(soon.status).toBe(429);
    expect(await soon.text()).toContain("Thank you. We read every request");
    expect(m.exec("SELECT email FROM access_requests").toArray()).toHaveLength(1);
  });

  it("keeps the view of a shared link, and never leaves the site", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    expect(await (await b.go("/?u=tsp&lb=3y")).text()).toContain('href="/signin?view=%3Fu%3Dtsp%26lb%3D3y"');
    expect(await (await b.go("/signin?view=%3Fu%3Dtsp%26lb%3D3y")).text()).toContain('name="view" value="?u=tsp&amp;lb=3y"');
    const res = await b.ask(TESTER, { view: "?u=tsp&lb=3y" });
    expect(await (await b.go(res.headers.get("location")!)).text()).toContain('name="view" value="?u=tsp&amp;lb=3y"');
    expect((await b.enter(lastCode(), { view: "?u=tsp&lb=3y" })).headers.get("location")).toBe("/?u=tsp&lb=3y");
    for (const [n, view] of ["//evil.example", "https://evil.example/?x", "/admin", "\\\\evil.example"].entries()) {
      const c = m.browser(`203.0.113.${20 + n}`);
      await c.ask(TESTER);
      expect((await c.enter(lastCode(), { view })).headers.get("location"), view).toBe("/");
    }
  });
});

describe("who gets in", () => {
  it("testers keep their level, a listed domain counts, and the lists fail closed (S3)", async () => {
    const m = await setUp();
    for (const [n, [email, tier, max]] of ([[TESTER, "public", 30], [FULL, "full", 100], ["new@staff.example.org", "public", 30]] as const).entries()) {
      const b = m.browser(`203.0.113.${n + 1}`);
      await b.signIn(email);
      expect(await (await b.go("/free/api/tier")).json(), email).toMatchObject({ tier, menu_max: max });
    }
    const broken = await setUp({ PS_TESTER_EMAILS: `${TESTER},not an address` });
    await broken.browser("203.0.113.1").ask(TESTER);
    expect(mails.filter((mail) => mail.to === TESTER)).toHaveLength(1);
  });

  it("answers the same for a listed and an unknown address: text, status, cookies (M2)", async () => {
    const m = await setUp();
    const seen: string[][] = [];
    for (const [ip, email] of [["203.0.113.1", TESTER], ["203.0.113.2", NOBODY]]) {
      const b = m.browser(ip);
      const answers: string[] = [];
      const note = async (res: Response) => {
        const text = (await res.text()).replaceAll(email, "ADDRESS");
        answers.push(JSON.stringify([res.status, [...res.headers].map(([k, v]) => [k, v.replace(/[0-9a-f]{64}/g, "SECRET")]), text]));
      };
      await note(await b.ask(email));
      await note(await b.go("/signin?step=code"));
      await note(await b.ask(email)); // within the minute
      const right = mails.length > 0 && mails[mails.length - 1].to === email ? lastCode() : "000000";
      for (let n = 0; n < 6; n += 1) await note(await b.enter(other(right)));
      for (let n = 0; n < 5; n += 1) {
        later(2 * MINUTE);
        await note(await b.ask(email)); // up to the hour's limit
      }
      seen.push(answers);
      later(2 * HOUR);
    }
    expect(seen[0]).toEqual(seen[1]);
    expect(new Set(mails.map((mail) => mail.to))).toEqual(new Set([TESTER]));
  });

  it("a failed mail lets nobody in and is not told; a store that is down refuses (F1)", async () => {
    const m = await setUp();
    mailStatus = 500;
    const b = m.browser("203.0.113.1");
    expect((await b.ask(TESTER)).status).toBe(303);
    expect(await app(await b.go("/"))).toBe(false);
    m.state.down = true;
    const res = await b.ask(TESTER);
    expect([res.status, await alert(res)]).toEqual([503, "Sign-in is not available right now. Please try again in a few minutes."]);
    expect((await b.enter("123456")).status).toBe(503);
    b.jar.set("ps_session", "a".repeat(64));
    expect((await b.go("/")).status).toBe(503);
    expect((await b.go("/free/api/symbols")).status).toBe(503);
    expect(b.jar.has("ps_session"), "a session is not thrown away for a store that is down").toBe(true);
  });
});

describe("the code (M4, F2)", () => {
  it("works once, for 15 minutes, in the browser that asked", async () => {
    const m = await setUp();
    const [b, thief] = [m.browser("203.0.113.1"), m.browser("203.0.113.2")];
    await b.ask(TESTER);
    const code = lastCode();
    await thief.ask(NOBODY);
    expect((await thief.enter(code)).status).toBe(400);
    expect((await m.browser("203.0.113.3").enter(code)).status).toBe(400);
    const ticket = b.jar.get("ps_ticket")!;
    expect((await b.enter(code)).status).toBe(303);
    const again = m.browser("203.0.113.1");
    again.jar.set("ps_ticket", ticket);
    expect(await alert(await again.enter(code))).toBe("That code no longer works. Please ask for a new one.");

    for (const [wait, status] of [[15 * MINUTE - 1, 303], [15 * MINUTE, 400]]) {
      later(HOUR);
      const c = m.browser("203.0.113.4");
      await c.ask(TESTER);
      later(wait);
      expect((await c.enter(lastCode())).status, String(wait)).toBe(status);
    }
  });

  it("allows the right code at the fifth try and refuses it at the sixth", async () => {
    const m = await setUp();
    for (const [n, wrong, status] of [[1, 4, 303], [2, 5, 400]]) {
      const b = m.browser(`203.0.113.${n}`);
      await b.ask(TESTER);
      const code = lastCode();
      for (let i = 0; i < wrong; i += 1) expect((await b.enter(other(code))).status).toBe(400);
      expect((await b.enter(code)).status).toBe(status);
    }
  });

  it("does not count what is no code", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.ask(TESTER);
    for (const text of ["", "12345", "1234567", "abcdef", "12 34"]) expect(await alert(await b.enter(text)), text).toBe("Please enter the 6 digits from the mail.");
    expect((await b.enter(lastCode())).status).toBe(303);
  });

  it("compares five of forty tries made at the same moment, and lets one of forty right ones in", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.ask(TESTER);
    const code = lastCode();
    const wrong = await Promise.all(Array.from({ length: 40 }, () => b.enter(other(code))));
    const said = await Promise.all(wrong.map(alert));
    expect(said.filter((text) => text === "That is not the code. Please check the mail and try again.")).toHaveLength(4);
    expect(m.exec("SELECT tries FROM login_codes").toArray()).toEqual([{ tries: 5 }]);

    const c = m.browser("203.0.113.2");
    await c.ask(TESTER);
    const right = lastCode();
    const all = await Promise.all(Array.from({ length: 40 }, () => c.enter(right)));
    expect(all.filter((res) => res.status === 303)).toHaveLength(1);
  });

  it("another browser cannot spoil a code a person already has (M6)", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.ask(TESTER);
    const code = lastCode();
    for (const ip of ["203.0.113.2", "203.0.113.3"]) {
      const stranger = m.browser(ip);
      for (let n = 0; n < 2; n += 1) {
        await stranger.ask(TESTER);
        for (let i = 0; i < 6; i += 1) await stranger.enter(other(lastCode()));
        later(MINUTE);
      }
    }
    expect((await b.enter(code)).status).toBe(303);
  });
});

describe("the limits", () => {
  it("one visitor: a code a minute and five an hour for an address, twenty a day", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    expect((await b.ask(TESTER)).status).toBe(303);
    later(MINUTE - 1);
    const soon = await b.ask(TESTER);
    expect([soon.status, await alert(soon)]).toEqual([429, "We sent a code less than a minute ago. Use that one, or wait a minute and ask again."]);
    later(1);
    for (let n = 2; n <= 5; n += 1) {
      expect((await b.ask(TESTER)).status, String(n)).toBe(303);
      later(MINUTE);
    }
    expect((await b.ask(TESTER)).status).toBe(429);
    for (let n = 6; n <= 20; n += 1) expect((await b.ask(`a${n}@staff.example.org`)).status, String(n)).toBe(303);
    const more = await b.ask("a21@staff.example.org");
    expect([more.status, await alert(more)]).toEqual([429, "That is too many codes for now. Please try again later."]);
    later(DAY);
    expect((await b.ask("a21@staff.example.org")).status).toBe(303);
  });

  it("one address: ten an hour from everyone together; an IPv6 network is one visitor", async () => {
    const m = await setUp();
    for (let n = 1; n <= 10; n += 1) expect((await m.browser(`203.0.113.${n}`).ask(TESTER)).status).toBe(303);
    expect((await m.browser("203.0.113.11").ask(TESTER)).status).toBe(429);
    expect((await m.browser("2001:db8:1:2::1").ask(FULL)).status).toBe(303);
    expect((await m.browser("2001:db8:1:2:ffff::9").ask(FULL)).status).toBe(429);
  });

  it("strangers cannot use up the mails kept for browsers that signed in before, not even with those people's addresses", async () => {
    const m = await setUp();
    const [b, other] = [m.browser("198.51.100.1"), m.browser("198.51.100.2")];
    await b.signIn(TESTER);
    await b.go("/logout");
    const people = Array.from({ length: 25 }, (_, n) => `a${n}@staff.example.org`);
    for (const [n, email] of people.entries()) await m.browser(`10.1.${n}.1`).signIn(email);
    later(2 * HOUR);
    for (let n = 0; n < 200; n += 1) expect((await m.browser(`10.0.${n}.1`).ask(people[n % 25])).status).toBe(303);
    expect(logs).toContain("sign-in: today's mail limit is reached");
    const before = mails.length;
    expect((await other.ask(FULL)).status, "told nothing").toBe(303);
    expect(mails.length, "a new browser: no mail").toBe(before);
    await b.signIn(TESTER);
    expect((await b.ask(FULL)).status).toBe(303);
    expect(mails.length, "the kept share is for the address that signed in there").toBe(before + 1);
  });

  it("the day's limit does not show whether an address is listed", async () => {
    const sent: number[] = [];
    for (const target of [TESTER, NOBODY]) {
      const m = await setUp();
      for (let n = 0; n < 199; n += 1) await m.browser(`10.0.${n}.1`).ask(`a${n}@staff.example.org`);
      await m.browser("198.51.100.1").ask(target);
      const before = mails.length;
      await m.browser("198.51.100.2").ask(FULL);
      sent.push(mails.length - before);
      vi.setSystemTime(new Date(NOW));
    }
    expect(sent).toEqual([0, 0]);
  });
});

describe("the session", () => {
  it("lasts 30 days, and Sign out ends it in the store too (S2)", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.signIn(TESTER);
    const session = b.jar.get("ps_session")!;
    later(30 * DAY - 1000);
    expect(await app(await b.go("/"))).toBe(true);
    const out = await b.go("/logout");
    expect([out.status, out.headers.get("location")]).toEqual([302, "/"]);
    expect(logins(b.jar)).toEqual([]);
    b.jar.set("ps_session", session);
    expect(await app(await b.go("/"))).toBe(false);
    b.jar.set("ps_admin", "x");
    expect((await b.go("/logout")).headers.get("location"), "the owner's browser").toBe("/cdn-cgi/access/logout");
    b.jar.clear();

    await b.signIn(TESTER);
    later(30 * DAY);
    const late = await b.go("/");
    expect(await late.text()).toContain("Sign Up");
    expect(logins(b.jar), "the page clears a session that has ended").toEqual([]);
  });

  it("ends when the owner deletes the person's request, and a new request does not wake it", async () => {
    const m = await setUp();
    const [b, second] = [m.browser("203.0.113.1"), m.browser("203.0.113.2")];
    await b.request(ANN);
    await b.enter(codeOf(mails.find((mail) => mail.to === ANN)!));
    await b.go("/request-access", { method: "POST", body: { email: ANN, version: "free", situation: "new", source: "friend" } });
    await second.ask(ANN);
    const open = lastCode();
    const [{ id }] = m.exec("SELECT id FROM access_requests WHERE version = 'y20'").toArray();
    const removed = await m.browser("203.0.113.9").go("/admin/requests/delete", { method: "POST", body: { id: String(id) }, headers: { "Cf-Access-Jwt-Assertion": assertion(), cookie: adminCookie } });
    expect(removed.status).toBe(303);
    expect(m.exec("SELECT * FROM access_requests").toArray(), "both versions go").toEqual([]);

    await m.browser("203.0.113.3").request(ANN);
    expect((await second.enter(open)).status).toBe(400);
    const refused = await b.go("/free/api/symbols");
    expect(refused.status).toBe(401);
    expect(await refused.json()).toMatchObject({ error: { code: "login_required" } });
    expect(b.jar.has("ps_session")).toBe(false);
  });

  it("Sign out and Cloudflare's login do not pretend: with the store down the session stays, to be ended later", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.signIn(TESTER);
    m.state.down = true;
    expect((await b.go("/logout")).status).toBe(503);
    expect((await b.go("/login", { headers: { "Cf-Access-Jwt-Assertion": assertion() } })).status).toBe(503);
    expect(b.jar.has("ps_session")).toBe(true);
    m.state.down = false;
    const session = b.jar.get("ps_session")!;
    expect((await b.go("/logout")).status).toBe(302);
    b.jar.set("ps_session", session);
    expect(await app(await b.go("/"))).toBe(false);
  });

  it("a second sign-in ends the first in the same browser", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.signIn(TESTER);
    const first = b.jar.get("ps_session")!;
    await b.signIn(FULL);
    const c = m.browser("203.0.113.2");
    c.jar.set("ps_session", first);
    expect((await c.go("/free/api/tier")).status).toBe(401);
    expect(m.exec("SELECT email FROM login_sessions").toArray()).toEqual([{ email: FULL }]);
  });

  it("the page puts right a cookie that says the wrong API", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.signIn(TESTER);
    b.jar.delete("ps_free");
    expect(await app(await b.go("/"))).toBe(true);
    expect(b.jar.get("ps_free")).toBe("1");

    const c = m.browser("203.0.113.2");
    await c.go("/login", { headers: { "Cf-Access-Jwt-Assertion": assertion() } });
    c.jar.set("ps_free", "1");
    expect(await app(await c.go("/"))).toBe(true);
    expect(c.jar.has("ps_free")).toBe(false);
    c.jar.set("ps_free", "1");
    m.env.PS_FREE_LOGIN = "off";
    expect(await app(await c.go("/")), "also while the free login is off").toBe(true);
    expect(c.jar.has("ps_free")).toBe(false);
  });

  it("the store holds no code, ticket or session, and no visitor", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.77");
    await b.ask(TESTER);
    const [code, ticket] = [lastCode(), b.jar.get("ps_ticket")!];
    expect(m.dump()).not.toMatch(new RegExp(`"${code}"|${ticket}|203\\.0\\.113`));
    await b.enter(code);
    for (const name of ["ps_session", "ps_known"]) expect(m.dump(), name).not.toContain(b.jar.get(name)!);
    later(31 * DAY);
    await b.ask(NOBODY);
    for (const table of ["login_asks", "login_codes"]) expect(m.exec(`SELECT * FROM ${table}`).toArray(), table).toHaveLength(1);
    expect(m.exec("SELECT * FROM login_sessions").toArray()).toEqual([]);
  });
});

describe("what a free session opens, and what it does not", () => {
  const TENSOR = "tensors/2026-12-29-1.0/0123456789abcdef/3y";

  it("serves nothing without one, on any spelling of an address (M1)", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    for (const session of [undefined, "", "x", "a".repeat(64), "A".repeat(64)]) {
      for (const path of ["/index.html", "/assets/app.js", "/free", "/free/", "/free/api", "/free/api/", "/free/api/tier", "/free/api/symbols", "/free/api/presets", `/free/api/${TENSOR}`, "/FREE/api/symbols", "/free/api/../../api/symbols", "/free/%61pi/symbols", "//free/api/symbols", "/signin/", "/signin/code", "/SIGNIN", "/signin/x"]) {
        b.jar.clear();
        b.jar.set("ps_free", "1");
        if (session !== undefined) b.jar.set("ps_session", session);
        const res = await b.go(path);
        expect(res.status, `${path} ${session}`).toBe(401);
        expect(await res.text(), path).not.toMatch(/the app|r2|SECRET/);
      }
    }
  });

  it("opens the app and its API, and keeps the answers out of every cache", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.signIn(TESTER);
    for (const path of ["symbols", TENSOR, "health", "tier"]) {
      const res = await b.go(`/free/api/${path}`);
      expect([res.status, res.headers.get("cache-control"), res.headers.has("x-ps-preview")], path).toEqual([200, "private, no-store", true]);
    }
    expect((await b.go("/free/api/unknown")).status).toBe(404);
  });

  it("never opens Cloudflare's side or the admin level, with a real admin cookie too (M3, M5)", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    await b.signIn(TESTER);
    b.jar.set("ps_admin", adminCookie.split("=")[1]);
    for (const path of ["/api/symbols", "/api/tier", "/api/ticker-requests", "/login", "/admin/requests", "/admin/requests.csv"]) expect((await b.go(path)).status, path).toBe(401);
    expect((await b.go("/admin/requests/delete", { method: "POST", body: { id: "1" } })).status).toBe(401);
    expect(await (await b.go("/free/api/tier")).json()).toMatchObject({ tier: "public", menu_max: 30 });
    expect(await (await b.go("/free/api/health")).json()).toMatchObject({ tier: null });
    for (const path of ["/free/api/ticker-requests", "/free/api/admin/requests"]) expect((await b.go(path)).status, path).toBe(404);
    expect(await app(await b.go("/free/api/../admin/requests")), "an unknown page of the app, not the list").toBe(true);
    const link = await b.go(`/?admin=${ADMIN}&u=tsp`);
    expect([link.status, link.headers.get("location")]).toEqual([302, `${SITE}/?u=tsp`]);
    expect(await (await b.go("/free/api/tier")).json()).toMatchObject({ tier: "public" });
  });

  it("one browser has one login, and Sign out ends both", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    const access = { "Cf-Access-Jwt-Assertion": assertion() };
    await b.go("/login", { headers: access });
    expect(await app(await b.go("/"))).toBe(true);
    await b.signIn(FULL);
    expect(b.jar.get("ps_login")).toBe("ended");
    const session = b.jar.get("ps_session")!;
    // back to Cloudflare's login: the free session ends, in the store too
    await b.go("/login", { headers: access });
    expect(logins(b.jar)).toEqual(["ps_login"]);
    const c = m.browser("203.0.113.2");
    c.jar.set("ps_session", session);
    expect(await app(await c.go("/"))).toBe(false);

    later(MINUTE);
    await b.signIn(FULL);
    expect((await b.go("/logout")).headers.get("location"), "Cloudflare's session ends too").toBe("/cdn-cgi/access/logout");
    expect(logins(b.jar)).toEqual([]);
    expect(await app(await b.go("/"))).toBe(false);
  });

  it("the forms are taken from this site only", async () => {
    const m = await setUp();
    const b = m.browser("203.0.113.1");
    for (const origin of ["https://evil.example", "null"]) {
      expect((await b.go("/signin", { method: "POST", body: { email: TESTER }, headers: { origin } })).status).toBe(403);
      expect((await b.go("/signin/code", { method: "POST", body: { code: "123456" }, headers: { origin } })).status).toBe(403);
    }
    expect((await b.go("/signin", { method: "POST", body: { email: "a@b.c, d@e.f" } })).status).toBe(400);
    expect((await b.go("/signin", { method: "POST", body: { email: "x".repeat(5000) } })).status).toBe(413);
    expect(mails).toEqual([]);
  });
});

it("changes nothing while it is off", async () => {
  const m = await setUp({ PS_FREE_LOGIN: "off" });
  const b = m.browser("203.0.113.1");
  expect((await b.request(ANN)).headers.get("location")).toBe("/pricing?sent=1#request");
  expect(await (await b.go("/?u=tsp")).text()).toContain('href="/login?u=tsp"');
  for (const path of ["/signin", "/free/api/symbols"]) expect((await b.go(path)).status, path).toBe(401);
  expect((await b.ask(TESTER)).status).toBe(401);
  expect(mails.map((mail) => mail.to)).toEqual(["owner@example.org"]);
});
