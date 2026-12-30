import { timingSafeEqual } from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import { expect, test, type Page } from "@playwright/test";
import initSqlJs, { type SqlValue } from "sql.js";
import worker, { AccessRequests, type Env } from "../../worker/index";

// The sign-in with a mailed code in a real browser (free login spec, S1 and S2): the whole Worker behind a
// loopback server, its store on a real SQLite, the built app as its files, the mock API as its data, and
// each mail caught. The widths are set here, so it runs on the desktop project alone (playwright.config.ts).
// Pictures for the owner: PS_SIGNIN_SHOTS=<folder>.
const SITE = "https://portfoliosight.ai";
const MOCK = `http://127.0.0.1:${process.env.PS_MOCK_PORT || 8791}`;
const TYPES: Record<string, string> = { html: "text/html", js: "text/javascript", css: "text/css", svg: "image/svg+xml", png: "image/png", woff2: "font/woff2" };
const SHOTS = process.env.PS_SIGNIN_SHOTS;

let server: http.Server;
let base = "";
let codes: string[] = [];
let asked: string[] = [];
let visitor = 0;
const realFetch = globalThis.fetch;

test.beforeAll(async () => {
  // the mock keeps what an earlier file switched off
  await realFetch(`${MOCK}/__mock/reset`, { method: "POST" });
  const db = new (await initSqlJs()).Database();
  const exec = (query: string, ...bindings: SqlValue[]) => {
    const statement = db.prepare(query);
    const rows: Record<string, unknown>[] = [];
    statement.bind(bindings);
    while (statement.step()) rows.push(statement.getAsObject());
    statement.free();
    return { toArray: () => rows };
  };
  const store = new AccessRequests({ storage: { sql: { exec } } } as unknown as DurableObjectState, {});
  Object.defineProperty(crypto.subtle, "timingSafeEqual", { configurable: true, value: (a: Uint8Array, b: Uint8Array) => timingSafeEqual(a, b) });
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    if (url.startsWith("https://api.mailchannels.net/")) {
      const code = /"subject":"(\d{6}) is your PortfolioSight code"/.exec(String(init?.body));
      if (code) codes.push(code[1]);
      return new Response(null, { status: 202 });
    }
    return realFetch(url.replace("https://api.portfoliosight.ai/v1/", `${MOCK}/api/`), init);
  };
  const generation = ((await (await realFetch(`${MOCK}/api/presets`)).json()) as { generation: string }).generation;
  const env = {
    PS_LOGIN: "access",
    PS_FREE_LOGIN: "on",
    PS_ACCESS_TEAM_DOMAIN: "https://unit.cloudflareaccess.com",
    PS_ACCESS_AUD: "aud",
    PS_GATE_SECRET: "local-test-gate-value",
    API_ORIGIN: "https://api.portfoliosight.ai",
    MAILCHANNELS_API_KEY: "key",
    MAILCHANNELS_DKIM_PRIVATE_KEY: "dkim",
    SHARE_FROM: "site@example.org",
    SHARE_REPLY_TO: "owner@example.org",
    DATA: {
      get: async (key: string) => {
        if (key === "meta/current.json") return { json: async () => ({ generation }) };
        const res = await realFetch(`${MOCK}/api/${key.replace(/^meta\/.*\/presets\.json$/, "presets").replace("meta/symbols.json", "symbols").replace(/\.json$/, "")}`);
        return res.ok ? { body: await res.text(), httpEtag: '"e"' } : null;
      },
    },
    ASSETS: {
      fetch: async (request: Request) => {
        const { pathname } = new URL(request.url);
        const file = pathname !== "/" && fs.existsSync(`dist${pathname}`) ? `dist${pathname}` : "dist/index.html";
        return new Response(fs.readFileSync(file), { headers: { "content-type": TYPES[file.split(".").pop()!] ?? "application/octet-stream" } });
      },
    },
    ACCESS_REQUESTS: { idFromName: () => ({}), get: () => ({ fetch: (url: string, init: RequestInit) => store.fetch(new Request(url, init)) }) },
  } as unknown as Env;
  server = http.createServer(async (req, res) => {
    const chunks: Buffer[] = [];
    for await (const chunk of req) chunks.push(chunk as Buffer);
    asked.push(`${req.method} ${new URL(req.url!, SITE).pathname}`);
    const headers = new Headers({ "cf-connecting-ip": `203.0.113.${visitor}` });
    for (const name of ["content-type", "cookie", "accept"]) if (req.headers[name]) headers.set(name, String(req.headers[name]));
    if (req.headers.origin) headers.set("origin", req.headers.origin === base ? SITE : req.headers.origin);
    const body = req.method === "GET" || req.method === "HEAD" ? undefined : Buffer.concat(chunks);
    const out = await worker.fetch(new Request(SITE + req.url, { method: req.method, headers, body, redirect: "manual" }), env, { waitUntil: () => undefined } as unknown as ExecutionContext);
    const sent: http.OutgoingHttpHeaders = Object.fromEntries(out.headers);
    const cookies = (out.headers as unknown as { getSetCookie(): string[] }).getSetCookie();
    if (cookies.length > 0) sent["set-cookie"] = cookies;
    res.writeHead(out.status, sent).end(Buffer.from(await out.arrayBuffer()));
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
test.afterAll(async () => {
  globalThis.fetch = realFetch;
  await new Promise((done) => server.close(done));
});
test.beforeEach(() => {
  codes = [];
  asked = [];
  visitor += 1;
});

const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/signin-${name}.png` });
};
const fits = async (page: Page) => {
  expect(await page.evaluate<number>("document.documentElement.scrollWidth - document.documentElement.clientWidth"), "nothing scrolls sideways").toBeLessThanOrEqual(0);
};
const wrong = (code: string) => String((Number(code) + 1) % 1_000_000).padStart(6, "0");

for (const [width, height] of [[390, 844], [1366, 768]]) {
  test(`at ${width} px a stranger goes from the form to the app, comes back signed in, and signs out`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    const email = `ann${width}@example.com`;
    await page.goto(base);
    await page.getByRole("link", { name: "Sign Up" }).click();
    await page.getByRole("link", { name: "Request access: $20 a year" }).click();
    await page.getByLabel("Your email").fill(email);
    await page.getByLabel("I am near or in retirement").check();
    await page.getByLabel("A friend or family member").check();
    await page.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText("Thank you. We read every request and will write to you. You have free access now.")).toBeVisible();
    await expect(page.getByText(email)).toBeVisible();
    expect(page.url()).not.toContain("ann");
    await fits(page);
    await shot(page, `${width}-1-code`);
    await expect(page.getByLabel("Your code"), "ready to type").toBeFocused();

    await expect.poll(() => codes.length).toBe(1);
    await page.keyboard.type(wrong(codes[0]));
    await page.keyboard.press("Enter");
    await expect(page.getByRole("alert")).toHaveText("That is not the code. Please check the mail and try again.");
    await shot(page, `${width}-2-wrong`);
    await page.getByLabel("Your code").fill(codes[0]);
    await page.getByRole("button", { name: "Open PortfolioSight" }).click();
    await expect(page.getByTestId("point-selected")).toBeAttached({ timeout: 30_000 });
    expect(new URL(page.url()).pathname).toBe("/");
    expect(asked.filter((one) => one.includes(" /api/")), "the app calls the free API only").toEqual([]);
    expect(asked).toContain("GET /free/api/presets");
    await shot(page, `${width}-3-app`);

    await page.goto(base);
    await expect(page.getByTestId("point-selected")).toBeAttached({ timeout: 30_000 });
    await page.goto(`${base}/logout`);
    await expect(page.getByRole("link", { name: "Sign In" })).toBeVisible();
    // what stays opens nothing: it only marks a browser that signed in before
    expect((await page.context().cookies()).map(({ name, path }) => [name, path])).toEqual([["ps_known", "/signin"]]);
  });
}

test("Sign In keeps the view of a shared link, works with the keyboard, and explains a used code", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const send = (path: string, body: Record<string, string>) => page.request.post(base + path, { form: body, headers: { origin: base }, maxRedirects: 0 });
  await send("/request-access", { email: "bob@example.com", version: "free", situation: "new", source: "friend" });
  await page.context().clearCookies();
  visitor += 100;
  await page.goto(`${base}/?u=tsp`);
  await page.getByRole("link", { name: "Sign In" }).click();
  await fits(page);
  await shot(page, "390-4-sign-in");
  await page.getByLabel("Your email").fill("Bob@Example.com");
  await page.keyboard.press("Enter");
  await expect(page.getByText("If this address has access, a 6-digit code is on its way to")).toBeVisible();
  await expect.poll(() => codes.length).toBe(2);
  await page.keyboard.type(codes[1]);
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("point-selected")).toBeAttached({ timeout: 30_000 });
  expect(new URL(page.url()).searchParams.get("u")).toBe("tsp");
  await page.goto(`${base}/signin?step=code`);
  await expect(page.getByRole("alert")).toHaveText("That code no longer works. Please ask for a new one.");
});
