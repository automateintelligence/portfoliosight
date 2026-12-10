// @vitest-environment jsdom
// Funds: a fund whose last close is older than the plotted results' date says so in its row.
import { cleanup, render, screen, within } from "@testing-library/react";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, expect, it } from "vitest";
import { parseTensor } from "../src/api/client";
import { Funds } from "../src/sections/Funds";
import type { Row } from "../src/state/store";

const here = path.dirname(fileURLToPath(import.meta.url));
const raw = JSON.parse(fs.readFileSync(path.join(here, "..", "fixtures", "guide2017_5y.json"), "utf8"));
const noop = () => undefined;
const noUpload = { upload: null, onUpload: noop, onDismissUpload: noop, onRequestTickers: noop };

afterEach(cleanup);

// Tensor asof 2026-11-16: the first fund last closed on 2026-11-12, the second on the asof day,
// the third has no last_close_date (a tensor stored before the field existed).
function lagging() {
  const funds: Record<string, unknown>[] = structuredClone(raw.universe.funds);
  funds[0].last_close_date = "2026-11-12";
  funds[1].last_close_date = "2026-11-16";
  delete funds[2].last_close_date;
  for (const f of funds.slice(3)) f.last_close_date = "2026-11-16";
  return parseTensor({ ...raw, asof: "2026-11-16", universe: { ...raw.universe, funds } });
}

function show() {
  const tensor = lagging();
  const rows: Row[] = tensor.universe.funds.map((f) => ({ id: f.id, name: f.name ?? f.id, amount: null }));
  render(<Funds rows={rows} unit="usd" tensor={tensor} symbols={null} mixStatus="ok" setAside={0} menuError={null} busy={false} menuMax={30} selected={null} onUnit={noop} onAmount={noop} onUseMenu={noop} onNeedSymbols={noop} {...noUpload} />);
  return tensor.universe.funds;
}
const row = (id: string) => within(screen.getByTestId(`fund-row-${id}`));

it("shows the last close day in the row of a fund in use whose data is older than the tensor's asof", () => {
  const funds = show();
  expect(row(funds[0].id).getByTestId("asof-note").textContent).toBe("prices as of 2026-11-12");
});

it("shows no such note for a fund on the asof day, or a fund without a last close day", () => {
  const funds = show();
  expect(row(funds[1].id).queryByTestId("asof-note")).toBeNull();
  expect(row(funds[2].id).queryByTestId("asof-note")).toBeNull();
  expect(screen.getAllByTestId("asof-note")).toHaveLength(1);
});
