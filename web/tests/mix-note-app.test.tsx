// @vitest-environment jsdom
// The page shows the note of a ready-made portfolio's starting mix, word for word, and only there.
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

const NOTE = "This example starts with the mix of a fund as of March 31, 2027.";

it.each([
  { what: "a note", note: NOTE, address: "/?u=guide2017&lb=5y", shown: NOTE },
  { what: "no note", note: null, address: "/?u=guide2017&lb=5y", shown: null },
  { what: "a service that does not send one yet", note: undefined, address: "/?u=guide2017&lb=5y", shown: null },
  { what: "a list of one's own", note: NOTE, address: "/?f=VTI:60,BND:40&unit=pct&lb=5y", shown: null },
])("$what", async ({ note, address, shown }) => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }));
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/api/tier")) return json({ tier: "public", menu_max: 30 });
    if (url.endsWith("/api/presets")) return json({ ...presets, presets: [{ ...presets.presets[0], allocation_note: note }] });
    if (url.includes("/api/tensors")) return json(RAW);
    return json({ error: { code: "not_found", message: "", details: null } }, 404);
  });
  window.history.replaceState(null, "", address);
  render(<App />);
  await waitFor(() => expect(screen.getByTestId("div-slider")).toBeTruthy(), { timeout: 5000 });
  if (screen.queryByTestId("funds-limit") === null) fireEvent.click(screen.getByTestId("chip-funds"));
  await waitFor(() => expect(screen.getByTestId("funds-limit")).toBeTruthy());
  expect(screen.queryByTestId("mix-note")?.textContent ?? null).toBe(shown);
});
