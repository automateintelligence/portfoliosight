// @vitest-environment jsdom
// The page and the access level /api/tier reports (access levels spec 5): the full level gets the
// larger limit in the funds list and no "Admin" tag; the tag stays the admin's.
import fs from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "../src/App";

const RAW = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), "fixtures/guide2017_5y.json"), "utf8"));
const G = RAW.generation as string;
const H = RAW.universe.hash as string;

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const presets = {
  generation: G,
  asof: RAW.asof,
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

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each([
  { tier: "public", menu_max: 30, limit: "Up to 30 funds.", tag: false },
  { tier: "full", menu_max: 100, limit: "Up to 100 funds.", tag: false },
  { tier: "admin", menu_max: 100, limit: "Up to 100 funds.", tag: true },
])("$tier: the funds list says $limit", async ({ tier, menu_max, limit, tag }) => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/api/tier")) return json({ tier, menu_max, login: "access" });
    if (url.endsWith("/api/presets")) return json(presets);
    if (url.includes(`/${H}/`)) return json(RAW);
    return json({ error: { code: "not_found", message: "", details: null } }, 404);
  });
  window.history.replaceState(null, "", "/?u=guide2017&lb=5y&r=20.5&d=0");
  render(<App />);
  await waitFor(() => expect(screen.getByTestId("div-slider")).toBeTruthy(), { timeout: 5000 });
  if (screen.queryByTestId("funds-limit") === null) fireEvent.click(screen.getByTestId("chip-funds"));
  await waitFor(() => expect(screen.getByTestId("funds-limit").textContent).toContain(limit));
  fireEvent.click(screen.getByTestId("chip-settings"));
  // the settings are on the page (the sign-out link is there while the login is on), so a missing tag means no tag
  await waitFor(() => expect(screen.getAllByRole("link", { name: "Sign out" })).toHaveLength(2)); // the top bar's and Settings' own
  expect(screen.queryByTestId("admin-tag") !== null).toBe(tag);
});
