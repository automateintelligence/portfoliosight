import fs from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import { chromium, expect, test, type Page } from "@playwright/test";
import { isLandingPicture, landingPage } from "../../worker/landing";
import { handleAccessRequest, isOpenRoute, PRICING_PATH, pricingPage, type PricingEnv } from "../../worker/pricing";

// The public landing and pricing pages in a real browser: the Worker's own pages and form behind a small loopback
// server, with a store that only remembers. The widths are set here, so it runs on the desktop project
// alone (playwright.config.ts). It is typechecked with the Worker (worker/tsconfig.json). Pictures for the owner: PS_PRICING_SHOTS=<folder>.
const SITE = "https://portfoliosight.ai";
const SIZES = [[390, 844], [768, 1024], [1024, 768], [1366, 768]] as const;
// the pictures' own width, and width / height in percent: nothing is squeezed
const SHAPE = [2184, 151];
const PHONE_SHAPE = [716, 50];
const SHOTS = process.env.PS_PRICING_SHOTS;

let server: http.Server;
let base = "";
let answer = "new";
let stored: Record<string, string>[] = [];

test.beforeAll(async () => {
  const env = {
    MAILCHANNELS_API_KEY: "test",
    ACCESS_REQUESTS: {
      idFromName: (name: string) => ({ name }),
      get: () => ({
        fetch: async (_url: string, init: RequestInit) => {
          if (answer === "down") return new Response(null, { status: 500 });
          if (answer === "new") stored.push(JSON.parse(String(init.body)) as Record<string, string>);
          return Response.json({ result: answer });
        },
      }),
    },
  } as unknown as PricingEnv;
  server = http.createServer(async (req, res) => {
    const chunks: Buffer[] = [];
    for await (const chunk of req) chunks.push(chunk as Buffer);
    const { pathname } = new URL(req.url!, SITE);
    if (isLandingPicture(req.method!, pathname)) {
      res.writeHead(200, { "content-type": "image/png" }).end(fs.readFileSync(`public${pathname}`));
      return;
    }
    if (pathname === "/") {
      const page = landingPage(new URL(req.url!, SITE).search);
      res.writeHead(200, Object.fromEntries(page.headers)).end(await page.text());
      return;
    }
    if (!isOpenRoute(req.method!, pathname)) {
      res.writeHead(404).end();
      return;
    }
    const headers = new Headers({ "content-type": req.headers["content-type"] ?? "" });
    // the browser's own Origin, with this server standing for the site; "null" stays "null"
    if (req.headers.origin) headers.set("origin", req.headers.origin === base ? SITE : req.headers.origin);
    const request = new Request(SITE + req.url, { method: req.method, headers, body: req.method === "POST" ? Buffer.concat(chunks) : undefined });
    const out = pathname === PRICING_PATH ? pricingPage(request) : await handleAccessRequest(request, env, { waitUntil: () => undefined });
    res.writeHead(out.status, Object.fromEntries(out.headers)).end(await out.text());
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
test.afterAll(() => new Promise((done) => server.close(done)));
test.beforeEach(() => {
  answer = "new";
  stored = [];
});

const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/pricing-${name}.png`, fullPage: true });
};
const send = (page: Page) => page.getByRole("button", { name: "Send request" });
async function fill(page: Page) {
  await page.getByLabel("Your email").fill("ann@example.com");
  await page.getByLabel("I am near or in retirement").check();
  await page.getByLabel("A friend or family member").check();
}

for (const [width, height] of SIZES) {
  test(`at ${width} px the landing page fits, shows the chart, and its buttons go to the login and the pricing page`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(`${base}/?u=tsp`);
    expect(await page.evaluate<number>("document.documentElement.scrollWidth - document.documentElement.clientWidth"), "nothing scrolls sideways").toBeLessThanOrEqual(0);
    expect(await page.getByRole("img").evaluate((img) => [(img as unknown as { naturalWidth: number }).naturalWidth, Math.round((100 * img.clientWidth) / img.clientHeight)])).toEqual(width < 720 ? PHONE_SHAPE : SHAPE);
    await expect(page.getByRole("link", { name: "Sign In" })).toHaveAttribute("href", "/login?u=tsp");
    for (const link of await page.getByRole("link").all()) expect((await link.boundingBox())!.height, "a thumb's size").toBeGreaterThanOrEqual(43.5);
    await shot(page, `${width}-0-landing`);
    await page.getByRole("link", { name: "Sign Up" }).click();
    await expect(page.getByRole("heading", { name: "Request access" })).toBeVisible();
    expect(new URL(page.url()).pathname).toBe(PRICING_PATH);
  });

  test(`at ${width} px the page fits, and each Request access goes to the form with its version chosen`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(base + PRICING_PATH);
    expect(await page.evaluate<number>("document.documentElement.scrollWidth - document.documentElement.clientWidth"), "nothing scrolls sideways").toBeLessThanOrEqual(0);
    const small = await page.locator("a.btn, button, label.pick, input[type=email]").evaluateAll((all) => all.filter((el) => el.getBoundingClientRect().height < 43.5).map((el) => el.textContent));
    expect(small, "a thumb's size").toEqual([]);
    const [logo, back] = [page.locator("h1 svg"), page.getByRole("link", { name: "Back to the main page" })];
    expect((await logo.boundingBox())!.width, "the logo is drawn").toBeGreaterThan(20);
    expect((await back.boundingBox())!.height, "a thumb's size").toBeGreaterThanOrEqual(43.5);
    await shot(page, `${width}-1-page`);
    await back.click();
    await expect(page.getByRole("link", { name: "Sign Up" })).toBeVisible();
    expect(new URL(page.url()).pathname).toBe("/");
    await page.goBack();
    for (const [name, value] of [["Free", "free"], ["$20 a year", "y20"], ["$100 a year", "y100"]]) {
      await page.getByRole("link", { name: `Request access: ${name}` }).click();
      await expect(page.locator("input[name=version]:checked")).toHaveValue(value);
      await expect(page.getByRole("heading", { name: "Request access" })).toBeInViewport();
    }
    await fill(page);
    await shot(page, `${width}-2-filled`);
    await send(page).click();
    await expect(page.getByRole("status")).toContainText("Thank you. We read every request and will write to you.");
    await shot(page, `${width}-3-sent`);
    expect(stored).toHaveLength(1);
    expect(stored[0]).toMatchObject({ email: "ann@example.com", version: "y100", situation: "retired", source: "friend" });
    expect(page.url()).not.toContain("ann");
    await page.reload();
    await expect(page.getByRole("status")).toBeVisible();
    expect(stored, "a reload does not send again").toHaveLength(1);
  });
}

test("the form works with the keyboard alone, and the hidden field is not in the way", async ({ page }) => {
  await page.goto(`${base}${PRICING_PATH}?version=y20#request`);
  await page.getByLabel("Your email").focus();
  await page.keyboard.type("ann@example.com");
  for (const name of ["version", "situation", "source"]) {
    await page.keyboard.press("Tab");
    await expect(page.locator(`input[name=${name}]:focus`)).toHaveCount(1);
    await page.keyboard.press("Space");
  }
  await page.keyboard.press("Tab");
  await expect(send(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status")).toBeVisible();
  expect(stored[0]).toMatchObject({ version: "y20", situation: "new", source: "friend" });
});

test("the browser's own autofill of a whole profile leaves the hidden field empty, and the request goes through", async () => {
  // Chromium leaves this field alone under any name; the check of the name itself is in tests/worker-pricing.test.ts
  // the full browser: the small headless build of the other tests has no autofill
  const full = await chromium.launch({ channel: "chromium" });
  const page = await full.newPage();
  await page.goto(`${base}${PRICING_PATH}?version=y20`);
  await page.getByLabel("I am near or in retirement").check();
  await page.getByLabel("A friend or family member").check();
  const devtools = await page.context().newCDPSession(page);
  await devtools.send("Autofill.enable");
  const { root } = await devtools.send("DOM.getDocument");
  const { nodeId } = await devtools.send("DOM.querySelector", { nodeId: root.nodeId, selector: "#email" });
  const { node } = await devtools.send("DOM.describeNode", { nodeId });
  const profile = {
    NAME_FULL: "Ann Example", COMPANY_NAME: "Example Co", EMAIL_ADDRESS: "ann@example.com", PHONE_HOME_WHOLE_NUMBER: "+12025550123",
    ADDRESS_HOME_LINE1: "1 Main St", ADDRESS_HOME_CITY: "Springfield", ADDRESS_HOME_STATE: "IL", ADDRESS_HOME_ZIP: "62701", ADDRESS_HOME_COUNTRY: "US",
  };
  const fields = Object.entries(profile).map(([name, value]) => ({ name, value }));
  // the browser reads the form a moment after the page loads
  await expect(async () => {
    await devtools.send("Autofill.trigger", { fieldId: node.backendNodeId, address: { fields } });
    await expect(page.getByLabel("Your email"), "autofill ran").toHaveValue("ann@example.com", { timeout: 1000 });
  }).toPass({ timeout: 20_000 });
  await expect(page.locator(".trap input")).toHaveValue("");
  await send(page).click();
  await expect(page.getByRole("status")).toBeVisible();
  expect(stored).toHaveLength(1);
  expect(stored[0]).toMatchObject({ email: "ann@example.com", version: "y20" });
  await full.close();
});

test("a request that was not saved says so and keeps what was typed", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const [state, text] of [["limited", "This one was not saved. Please try again tomorrow."], ["down", "Your request was not saved. Please try again later."]]) {
    answer = state;
    await page.goto(`${base}${PRICING_PATH}?version=y20`);
    await fill(page);
    await send(page).click();
    await expect(page.getByRole("alert")).toContainText(text);
    await expect(page.getByRole("alert"), "on the screen, not under the versions").toBeInViewport();
    await expect(page.getByLabel("Your email")).toHaveValue("ann@example.com");
    await expect(page.locator("input[name=version]:checked")).toHaveValue("y20");
    await shot(page, `390-4-${state}`);
  }
});
