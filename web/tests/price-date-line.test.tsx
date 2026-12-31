// @vitest-environment jsdom
// The details line and the dated notice are true for every fund: when some funds in use last
// closed before the results' date, both say how many and the oldest day.
import fs from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "../src/App";

const RAW = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), "fixtures/guide2017_5y.json"), "utf8"));
const { generation: G, asof: ASOF } = RAW as { generation: string; asof: string };
const H = RAW.universe.hash as string;
const N = RAW.universe.funds.length as number;

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** The page with details on; `days` are the last close days of the first funds, the rest are on ASOF. */
async function page(days: (string | null)[], behind = 0) {
  const tensor = structuredClone(RAW);
  tensor.universe.funds.forEach((f: { last_close_date?: string | null }, i: number) => {
    f.last_close_date = i < days.length ? days[i] : ASOF;
  });
  const presets = {
    generation: G,
    asof: ASOF,
    presets: [
      {
        id: "guide2017",
        name: "Example Portfolio",
        hash: H,
        funds: RAW.universe.funds.map((f: { id: string; name: string }) => ({ id: f.id, name: f.name })),
        allocation: null,
        allocation_unit: null,
        lookbacks: { "5y": { status: "ready", url: `/api/tensors/${G}/${H}/5y` } },
      },
    ],
  };
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/api/tier")) return json({ tier: "public", menu_max: 30, login: "access" });
    if (url.endsWith("/api/health")) return json({ status: "ok", generation: G, asof: ASOF, asof_trading_days_behind: behind });
    if (url.endsWith("/api/presets")) return json(presets);
    if (url.includes(`/${H}/`)) return json(tensor);
    return json({ error: { code: "not_found", message: "", details: null } }, 404);
  });
  window.history.replaceState(null, "", "/?u=guide2017&lb=5y&r=20.5&d=0");
  render(<App />);
  await waitFor(() => expect(screen.getByTestId("div-slider")).toBeTruthy(), { timeout: 5000 });
  fireEvent.click(screen.getByTestId("details-toggle"));
  await waitFor(() => expect(screen.getByText("History used")).toBeTruthy());
}
const historyUsed = () => screen.getByText("History used").nextElementSibling?.textContent;
const rows = RAW.lookback.rows as number;

it("the details line counts the funds with an earlier last price and gives the oldest day", async () => {
  await page(["2026-10-09", "2026-10-07", null]);
  expect(historyUsed()).toBe(`${RAW.lookback.start} to 2026-10-07 (${rows} trading days) · prices through ${ASOF} (2 of ${N} funds earlier, oldest 2026-10-07)`);
});

it("the details line is the plain date when every fund is on the results' date", async () => {
  await page([]);
  expect(historyUsed()).toBe(`${RAW.lookback.start} to ${RAW.lookback.end} (${rows} trading days) · prices through ${ASOF}`);
});

it("the notice of a stopped nightly says the same about late funds", async () => {
  await page(["2026-10-09"], 3);
  await waitFor(() => expect(screen.getByText(/nightly refresh has not run/)).toBeTruthy());
  expect(screen.getByText(/nightly refresh has not run/).textContent).toBe(
    `Prices through ${ASOF} (1 of ${N} funds earlier, oldest 2026-10-09); the nightly refresh has not run since then.`,
  );
});
