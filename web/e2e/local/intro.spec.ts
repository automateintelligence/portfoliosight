import { expect, test, type Page } from "@playwright/test";

// The intro, Help, the top bar and the Stress tests strip in a real browser (intro spec 10: S1 to S3,
// S5 and M1). The widths are set here, so it runs on the desktop project alone (playwright.config.ts).
const THEMES = ["ks-dark", "light", "hud", "grid"] as const;
const SIZES = [
  { width: 390, height: 844 },
  { width: 1024, height: 768 },
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
];

test.beforeEach(async ({ request }) => {
  await request.post("/__mock/reset");
});

const ready = async (page: Page, query = "") => {
  await page.goto(`/${query ? `?${query}` : ""}`);
  await expect(page.getByTestId("point-selected")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
};
const returning = (page: Page) => page.addInitScript(() => localStorage.setItem("ps.intro", "done"));
const box = async (page: Page, id: string) => (await page.getByTestId(id).boundingBox())!;
const settled = async (page: Page) => {
  await expect
    .poll(async () => {
      const y = await page.evaluate(() => window.scrollY);
      await page.waitForTimeout(150);
      return (await page.evaluate(() => window.scrollY)) === y;
    })
    .toBe(true);
};
const noSideScroll = async (page: Page, where: string) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), `${where}: nothing scrolls sideways`).toBeLessThanOrEqual(0);

/** Whether a press in the middle of the control reaches it, once it is scrolled into view. */
const reachable = (page: Page, id: string) =>
  page.getByTestId(id).evaluate((el) => {
    el.scrollIntoView({ block: "nearest", inline: "nearest" });
    const r = el.getBoundingClientRect();
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !!hit && (el === hit || el.contains(hit));
  });

for (const { width, height } of SIZES) {
  test(`S1 a new visitor at ${width} px: the welcome first, then step 1 beside the chart after scrolling`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await ready(page);
    const welcome = await box(page, "welcome");
    const chart = await box(page, "chart");
    expect(welcome.y + welcome.height).toBeLessThanOrEqual(chart.y);
    await expect(page.getByTestId("help-panel")).toHaveCount(0);
    await page.mouse.move(width / 2, height / 2);
    await page.mouse.wheel(0, welcome.height);
    const panel = page.getByTestId("help-panel");
    await expect(panel).toContainText("Step 1 of 5");
    await settled(page);
    expect(await page.evaluate(() => document.activeElement?.tagName), "no focus is taken").toBe("BODY");
    const p = (await panel.boundingBox())!;
    const c = await box(page, "chart");
    if (width >= 1024) expect(p.x + p.width, "the panel is beside the chart, at its left").toBeLessThanOrEqual(c.x);
    else expect(p.height, "the strip takes at most 40% of the height").toBeLessThanOrEqual(height * 0.4 + 1);
    await noSideScroll(page, String(width));
    // F3: closed, it stays closed
    await page.getByLabel("Close help").click();
    await page.mouse.wheel(0, 300);
    await settled(page);
    await expect(panel).toHaveCount(0);
    await page.reload();
    await expect(page.getByTestId("point-selected")).toBeVisible();
    await expect(page.getByTestId("welcome")).toHaveCount(0);
  });

  test(`S2 M1 at ${width} px with Help open every control can be reached, in every look`, async ({ page }) => {
    test.setTimeout(150_000);
    await returning(page);
    await page.setViewportSize({ width, height });
    for (const theme of THEMES) {
      const where = `${width} ${theme}`;
      await ready(page, `t=${theme}`);
      await page.getByTestId("help-open").click();
      await expect(page.getByTestId("help-panel")).toBeVisible();
      await noSideScroll(page, where);
      for (const id of ["funds", "stress", "trades", "settings"]) {
        await page.getByTestId(`chip-${id}`).click();
        await expect(page.getByTestId(`section-${id}`)).toHaveAttribute("aria-expanded", "true");
        await settled(page);
        await noSideScroll(page, `${where} ${id} open`);
      }
      for (const id of ["risk-slider", "div-slider", "details-toggle", "stress-gfc2008", "fund-add", "funds-empty", "funds-upload", "trades-export", "caps-reset", "footer-cta"]) {
        expect(await reachable(page, id), `${where}: ${id} is clear of the panel`).toBe(true);
      }
      const chart = await box(page, "chart");
      expect(chart.width, `${where}: the chart keeps a usable width`).toBeGreaterThan(width < 1024 ? 300 : 400);
      // the strips' parts stay inside them
      const spill = await page.evaluate(() =>
        [...document.querySelectorAll(".strip, .stress, .crisis, .range, .hdr-in")].filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => `${el.className} ${el.scrollWidth}>${el.clientWidth}`),
      );
      expect(spill, `${where}: nothing spills out of a strip or the top bar`).toEqual([]);
      // the choice of the fund list is remembered: start the next look closed
      await page.evaluate(() => localStorage.setItem("ps.funds", "closed"));
    }
  });
}

test("S3 a returning visitor sees Help and no welcome, and the top bar in the owner's order, in every look", async ({ page }) => {
  await returning(page);
  for (const { width, height } of [...SIZES, { width: 769, height: 1024 }, { width: 1366, height: 768 }]) {
    await page.setViewportSize({ width, height });
    for (const theme of THEMES) {
      const where = `${width} ${theme}`;
      await ready(page, `t=${theme}`);
      await expect(page.getByTestId("welcome")).toHaveCount(0);
      await expect(page.getByTestId("help-panel")).toHaveCount(0);
      const first = width >= 1024 ? ["chip-funds", "chip-stress", "chip-trades", "chip-settings"] : [];
      const ids = [...first, "help-open", ...(width >= 1024 ? ["pricing-link"] : []), "preset-menu", "share-open", "theme-switch"];
      const word = (await page.locator(".wordmark").boundingBox())!;
      let right = word.x + word.width;
      for (const id of ids) {
        const b = await box(page, id);
        expect(b.x, `${where}: ${id} follows what is before it`).toBeGreaterThanOrEqual(right - 0.5);
        right = b.x + b.width;
      }
      expect(right, `${where}: the bar fits`).toBeLessThanOrEqual(width);
      await noSideScroll(page, where);
      // both bars stay in view while the page scrolls
      await page.evaluate(() => window.scrollTo(0, 700));
      for (const id of ["help-open", "chip-stress"]) expect((await box(page, id)).y, `${where}: ${id} stays at the top`).toBeLessThan(110);
      await page.evaluate(() => window.scrollTo(0, 0));
    }
  }
});

test("the topics of Help have bullets and underlines, and a click opens one", async ({ page }) => {
  await returning(page);
  for (const { width, height } of SIZES) {
    await page.setViewportSize({ width, height });
    for (const theme of THEMES) {
      const where = `${width} ${theme}`;
      await ready(page, `t=${theme}`);
      await page.getByTestId("help-open").click();
      const list = page.getByTestId("help-panel").getByRole("list");
      const topics = list.getByRole("button");
      await expect(topics).toHaveCount(6);
      for (const topic of await topics.all()) {
        await expect(topic, where).toHaveCSS("text-decoration-line", "underline");
        expect(await topic.evaluate((el) => getComputedStyle(el, "::before").content), where).toContain("•");
      }
      await noSideScroll(page, where);
      if (process.env.PS_PRICING_SHOTS) await page.getByTestId("help-panel").screenshot({ path: `${process.env.PS_PRICING_SHOTS}/help-${width}-${theme}.png` });
      await topics.nth(1).click();
      await expect(page.getByRole("button", { name: "All topics" })).toBeVisible();
      await page.getByLabel("Close help").click();
    }
  }
});

test("while the login is on, Sign out is in view at the top at every width, in every look", async ({ page }) => {
  await returning(page);
  await page.route("**/api/tier", (route) => route.fulfill({ json: { tier: "full", menu_max: 100, login: "access" } }));
  for (const { width, height } of [{ width: 320, height: 740 }, { width: 360, height: 740 }, ...SIZES, { width: 769, height: 1024 }, { width: 1366, height: 768 }]) {
    await page.setViewportSize({ width, height });
    for (const theme of THEMES) {
      const where = `${width} ${theme}`;
      await ready(page, `t=${theme}`);
      const button = page.getByTestId("sign-out");
      await expect(button, where).toHaveAttribute("href", "/logout");
      await expect(button, where).toHaveAccessibleName("Sign out");
      const b = await box(page, "sign-out");
      expect(b.x, `${where}: in view`).toBeGreaterThanOrEqual(0);
      expect(b.x + b.width, `${where}: in view`).toBeLessThanOrEqual(width);
      expect(b.y, `${where}: at the top`).toBeLessThan(110);
      if (width <= 768) expect(Math.min(b.width, b.height), `${where}: 44 px`).toBeGreaterThanOrEqual(44);
      expect(await reachable(page, "sign-out"), `${where}: a press reaches it`).toBe(true);
      if (width >= 1024) {
        const before = await box(page, "theme-switch");
        expect(b.x, `${where}: after the look switch`).toBeGreaterThanOrEqual(before.x + before.width - 0.5);
      }
      // nothing in the bar is squeezed to make room for it
      const squeezed = await page.locator(".hdr").evaluate((el) => [...el.querySelectorAll<HTMLElement>("button, a, .preset-name")].filter((b) => b.offsetWidth > 0 && (b.scrollWidth > b.clientWidth + 1 || (b.classList.contains("btn-icon") && b.offsetWidth < 36))).map((b) => b.dataset.testid ?? b.className));
      expect(squeezed, `${where}: squeezed`).toEqual([]);
      await noSideScroll(page, where);
    }
  }
  await page.unroute("**/api/tier");
  await ready(page);
  await expect(page.getByTestId("sign-out"), "with the login off there is none").toHaveCount(0);
});

test("on a small phone the top bar's four buttons keep a thumb's size and nothing scrolls sideways, in every look", async ({ page }) => {
  await returning(page);
  for (const width of [320, 360, 375]) {
    await page.setViewportSize({ width, height: 740 });
    for (const theme of THEMES) {
      const where = `${width} ${theme}`;
      await ready(page, `t=${theme}`);
      await noSideScroll(page, where);
      const glyph = (await page.locator(".wordmark-glyph").boundingBox())!;
      let right = glyph.x + glyph.width;
      for (const id of ["help-open", "preset-menu", "share-open", "theme-switch"]) {
        const b = await box(page, id);
        expect(b.x, `${where}: ${id} follows what is before it`).toBeGreaterThanOrEqual(right - 0.5);
        expect(Math.min(b.width, b.height), `${where}: ${id} is 44 px`).toBeGreaterThanOrEqual(44);
        right = b.x + b.width;
      }
      expect(right, `${where}: the bar fits`).toBeLessThanOrEqual(width);
      await expect(page.getByRole("heading", { level: 1 }), "the site's name is still read out").toHaveAccessibleName(/PortfolioSight/i);
      const word = page.locator(".wordmark span");
      if (width >= 360) expect((await word.boundingBox())!.width, `${where}: the name shows`).toBeGreaterThan(60);
    }
  }
});

test("S5 at 1920 x 1080 and 1366 x 768 the sliders, Selected mix and the three crises share one screen, and the crises follow the slider", async ({ page }) => {
  await returning(page);
  for (const [width, height] of [[1920, 1080], [1366, 768]]) {
    await page.setViewportSize({ width, height });
    for (const theme of THEMES) {
      await ready(page, `t=${theme}`);
      const strip = await box(page, "section-stress");
      expect(strip.y + strip.height, `${width}x${height} ${theme}: Stress tests ends on the first screen`).toBeLessThanOrEqual(height);
      await expect(page.locator(".advice")).toBeInViewport();
      expect((await box(page, "chart")).height).toBeGreaterThanOrEqual(330);
    }
    const figures = () => page.locator(".crisis .big").allTextContents();
    const before = await figures();
    await page.getByTestId("risk-slider").focus();
    for (let i = 0; i < 6; i++) await page.keyboard.press("PageDown");
    await expect.poll(figures).not.toEqual(before);
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
  }
});

test("on a phone every control of the welcome, the panel and the strip is at least 44 px to a finger", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await ready(page);
  const small = (root: string) =>
    page.locator(root).evaluate((el) =>
      [...el.querySelectorAll("button, summary")].filter((b) => {
        const r = b.getBoundingClientRect();
        return r.height > 0 && (r.height < 43.5 || r.width < 43.5) && !b.classList.contains("why");
      }).map((b) => `${b.textContent} ${b.getBoundingClientRect().height}`),
    );
  expect(await small('[data-testid="welcome"]')).toEqual([]);
  await page.getByText("Show me how").click();
  for (let i = 1; i <= 5; i++) {
    await expect(page.getByTestId("help-panel")).toContainText(`Step ${i} of 5`);
    expect(await small('[data-testid="help-panel"]'), `step ${i}`).toEqual([]);
    if (i < 5) await page.getByTestId("help-panel").getByRole("button", { name: "Next" }).click();
  }
  await page.getByTestId("help-panel").getByRole("button", { name: "All topics" }).click();
  expect(await small('[data-testid="help-panel"]')).toEqual([]);
});

test("S4 a portfolio typed in with step 3 alone: empty list, two tickers, amounts, recalculate", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await ready(page);
  await page.getByText("Show me how").click();
  const panel = page.getByTestId("help-panel");
  await panel.getByRole("button", { name: "Next" }).click();
  await panel.getByRole("button", { name: "Show Stress tests" }).click();
  await expect(page.getByTestId("section-stress")).toBeInViewport({ ratio: 1 });
  await panel.getByRole("button", { name: "Next" }).click();
  await panel.getByRole("button", { name: "Open Funds & amounts" }).click();
  await page.getByTestId("funds-empty").click();
  await expect(page.locator('[data-testid^="fund-row-"]')).toHaveCount(0);
  await expect(page.getByTestId("point-current"), "the chart keeps the example until Recalculate").toBeVisible();
  for (const id of ["SGOV", "VTIP"]) {
    await page.getByTestId("fund-add").fill(id);
    await page.getByTestId("fund-add").press("Enter");
  }
  await page.getByTestId("unit-toggle").getByText("$").click();
  await page.getByTestId("fund-row-SGOV").locator("input").fill("6000");
  await page.getByTestId("fund-row-VTIP").locator("input").fill("4000");
  await page.getByTestId("use-menu").click();
  await expect(page.getByTestId("mix-entered-SGOV")).toHaveText("60.0%");
  await expect(page.getByTestId("strip-sub")).toHaveText("over one year on your $10,000");
});

test("nothing on the chart is behind the legend or on a line's name, with Details on, in every look", async ({ page }) => {
  await returning(page);
  for (const { width, height } of [...SIZES, { width: 1366, height: 768 }]) {
    await page.setViewportSize({ width, height });
    for (const theme of THEMES) {
      const where = `${width} ${theme}`;
      await ready(page, `t=${theme}&x=1`);
      await expect(page.locator(".fund-dot").first()).toBeVisible();
      const seen = await page.getByTestId("chart").evaluate((el) => {
        const boxes = (q: string) => [...el.querySelectorAll(q)].map((n) => ({ name: `${q} ${(n.textContent ?? "").slice(0, 24)}`, r: n.getBoundingClientRect() })).filter((b) => b.r.width > 0);
        const touch = (a: DOMRect, b: DOMRect) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
        const legend = boxes(".legend-title, .ramp, .legend .keys li, .legend-tech");
        const marks = boxes(".fund-dot circle:not(.fund-hit), .fund-dot text, [data-testid^='frontier-label-']");
        const names = boxes("[data-testid^='frontier-label-']");
        const tickers = boxes(".fund-dot text");
        return {
          legend: legend.length,
          behind: legend.flatMap((l) => marks.filter((m) => touch(l.r, m.r)).map((m) => `${m.name} behind ${l.name}`)),
          onName: names.flatMap((n) => tickers.filter((t) => touch(n.r, t.r)).map((t) => `${t.name} on ${n.name}`)),
          outside: legend.filter((l) => l.r.right > el.getBoundingClientRect().right).map((l) => l.name),
        };
      });
      expect(seen.legend, where).toBeGreaterThan(1);
      expect(seen.behind, where).toEqual([]);
      expect(seen.onName, where).toEqual([]);
      expect(seen.outside, where).toEqual([]);
    }
  }
});

test("Stress tests starts open, closes at its title, and its button in the top bar opens it again", async ({ page }) => {
  await returning(page);
  for (const [width, height] of [[390, 844], [1366, 768]]) {
    await page.setViewportSize({ width, height });
    await ready(page);
    const strip = page.getByTestId("section-stress");
    await expect(page.getByTestId("stress-gfc2008")).toBeVisible();
    const open = (await strip.boundingBox())!.height;
    await page.getByTestId("toggle-stress").click();
    await expect(strip).toHaveAttribute("aria-expanded", "false");
    await expect(page.getByTestId("stress-gfc2008")).toBeHidden();
    expect((await strip.boundingBox())!.height, "closed, it gives its room back").toBeLessThan(open - 20);
    await page.getByTestId("chip-stress").click();
    await expect(page.getByTestId("stress-gfc2008")).toBeVisible();
  }
});

test("Show me how takes the welcome away, and step 1 fits in the side panel without scrolling", async ({ page }) => {
  for (const [width, height] of [[1366, 768], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width, height });
    await ready(page);
    await page.getByText("Show me how").click();
    await expect(page.getByTestId("welcome")).toHaveCount(0);
    await settled(page);
    expect((await box(page, "chart")).y, "the whole chart is in view, under the top bar").toBeGreaterThanOrEqual(60);
    const body = page.locator(".help-body");
    expect(await body.evaluate((el) => el.scrollHeight - el.clientHeight), `${width} x ${height}: step 1 fits`).toBeLessThanOrEqual(0);
    const size = (q: string) => page.locator(q).first().evaluate((el) => getComputedStyle(el).fontSize);
    expect(await size(".help-body p"), "the size of the Stress tests title").toBe(await size(".stress .heading"));
  }
});

test("F2 the welcome and Help work when the chart cannot load", async ({ page, request }) => {
  await request.post("/__mock/config", { data: { noGeneration: true } });
  await page.goto("/");
  await expect(page.getByTestId("chart")).toContainText("price data is not loaded yet");
  await expect(page.getByTestId("welcome")).toBeVisible();
  await page.getByTestId("help-open").click();
  await expect(page.getByTestId("help-panel").getByRole("listitem")).toHaveCount(6);
});
