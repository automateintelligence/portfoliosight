// @vitest-environment jsdom
// The welcome, the Help panel, the top bar and the Stress tests strip (intro spec 2, 5, 6, 8).
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import fs from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "../src/App";
import { steps } from "../src/help/pages";
import { parseTensor } from "../src/api/client";
import { Stress } from "../src/sections/Stress";

const raw = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), "fixtures/guide2017_5y.json"), "utf8"));
let menuMax = 30;
let width = 1600;

const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
beforeEach(() => {
  menuMax = 30;
  width = 1600;
  localStorage.clear();
  window.history.replaceState(null, "", "/");
  Object.defineProperty(window, "scrollY", { value: 0, configurable: true, writable: true });
  vi.stubGlobal("matchMedia", (query: string) => {
    const min = /min-width: (\d+)px/.exec(query);
    const max = /max-width: (\d+)px/.exec(query);
    const matches = Boolean((min || max) && (!min || width >= Number(min[1])) && (!max || width <= Number(max[1])));
    return { matches, media: query, addEventListener: () => undefined, removeEventListener: () => undefined };
  });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/api/tier")) return answer({ tier: menuMax === 30 ? "public" : "full", menu_max: menuMax });
    return new Response("{}", { status: 404 });
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const welcome = () => screen.queryByTestId("welcome");
const panel = () => screen.queryByTestId("help-panel");
const helpButton = () => screen.getByTestId("help-open");
const scroll = (y: number) =>
  act(() => {
    (window as unknown as { scrollY: number }).scrollY = y;
    fireEvent.scroll(window);
  });
const seen = () => localStorage.setItem("ps.intro", "done");

it("a new visitor sees the welcome and no panel; a returning visitor sees Help and no welcome", () => {
  render(<App />);
  expect(within(welcome()!).getByText("Welcome to PortfolioSight")).toBeTruthy();
  expect(panel()).toBeNull();
  cleanup();
  seen();
  render(<App />);
  expect(welcome()).toBeNull();
  expect(helpButton().textContent).toBe("Help");
  scroll(500);
  expect(panel(), "nothing opens by itself for a returning visitor").toBeNull();
});

it("Skip removes the welcome for good, and nothing opens by itself after it", () => {
  render(<App />);
  fireEvent.click(screen.getByText("Skip"));
  expect(welcome()).toBeNull();
  expect(localStorage.getItem("ps.intro")).toBe("done");
  scroll(500);
  expect(panel()).toBeNull();
});

it("scrolling the welcome away opens step 1 once, without taking focus; closed, it stays closed", () => {
  render(<App />);
  const top = { value: 80 };
  welcome()!.getBoundingClientRect = () => ({ top: top.value, height: 200, bottom: top.value + 200 }) as DOMRect;
  const focused = document.activeElement;
  scroll(20);
  expect(panel(), "a small scroll does not open it").toBeNull();
  top.value = -100;
  scroll(180);
  expect(within(panel()!).getByText("Step 1 of 5")).toBeTruthy();
  expect(document.activeElement).toBe(focused);
  expect(localStorage.getItem("ps.intro"), "opening is not the end of the intro").toBeNull();
  fireEvent.click(screen.getByLabelText("Close help"));
  expect(panel()).toBeNull();
  expect(localStorage.getItem("ps.intro")).toBe("done");
  expect(welcome(), "the welcome stays where it is until the next visit").not.toBeNull();
  scroll(400);
  expect(panel()).toBeNull();
});

it("Show me how opens step 1; Next and Back walk the steps; Done ends the intro", () => {
  render(<App />);
  fireEvent.click(screen.getByText("Show me how"));
  expect(welcome(), "the welcome goes away").toBeNull();
  for (let i = 0; i < steps.length; i++) {
    expect(within(panel()!).getByText(`Step ${i + 1} of 5`)).toBeTruthy();
    expect(within(panel()!).getByText(steps[i].title)).toBeTruthy();
    if (i < steps.length - 1) fireEvent.click(within(panel()!).getByText("Next"));
  }
  expect(within(panel()!).queryByText("Next")).toBeNull();
  fireEvent.click(within(panel()!).getByText("Back"));
  expect(within(panel()!).getByText("Step 4 of 5")).toBeTruthy();
  fireEvent.click(within(panel()!).getByText("Next"));
  expect(localStorage.getItem("ps.intro")).toBeNull();
  fireEvent.click(within(panel()!).getByText("Done"));
  expect(panel()).toBeNull();
  expect(localStorage.getItem("ps.intro")).toBe("done");
});

it("Help lists the six topics, takes focus, and gives it back on Escape or a second click", () => {
  seen();
  render(<App />);
  fireEvent.click(helpButton());
  expect(helpButton().getAttribute("aria-expanded")).toBe("true");
  const items = within(panel()!).getByRole("list");
  expect(within(items).getAllByRole("button")).toHaveLength(6);
  expect(panel()!.contains(document.activeElement)).toBe(true);
  fireEvent.click(within(items).getByText(steps[2].title));
  expect(within(panel()!).getByText("Step 3 of 5")).toBeTruthy();
  fireEvent.click(within(panel()!).getByText("All topics"));
  expect(within(within(panel()!).getByRole("list")).getAllByRole("button")).toHaveLength(6);
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(panel()).toBeNull();
  expect(document.activeElement).toBe(helpButton());
  fireEvent.click(helpButton());
  fireEvent.click(helpButton());
  expect(panel()).toBeNull();
});

it("the panel's button opens Funds & amounts, and the text names the visitor's own limit", async () => {
  menuMax = 100;
  seen();
  render(<App />);
  fireEvent.click(helpButton());
  fireEvent.click(within(panel()!).getByText(steps[2].title));
  await waitFor(() => expect(panel()!.textContent).toContain("up to 100 tickers"));
  expect(panel()!.textContent).not.toMatch(/\*\*|\{n\}/);
  expect(screen.getByTestId("section-funds").getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(within(panel()!).getByText("Open Funds & amounts"));
  expect(screen.getByTestId("section-funds").getAttribute("aria-expanded")).toBe("true");
});

it("between 1024 and 1439 px opening Help moves an open fund list below the chart and keeps what was typed", () => {
  seen();
  width = 1200;
  render(<App />);
  fireEvent.click(screen.getByTestId("chip-funds"));
  fireEvent.change(screen.getByTestId("fund-add"), { target: { value: "typed" } });
  expect(document.querySelector(".stage")!.classList.contains("funds-below")).toBe(false);
  fireEvent.click(helpButton());
  expect(document.querySelector(".stage")!.classList.contains("funds-below")).toBe(true);
  expect((screen.getByTestId("fund-add") as HTMLInputElement).value).toBe("typed");
  fireEvent.click(helpButton());
  expect(document.querySelector(".stage")!.classList.contains("funds-below")).toBe(false);
  expect((screen.getByTestId("fund-add") as HTMLInputElement).value).toBe("typed");
  cleanup();
  width = 1440;
  render(<App />);
  fireEvent.click(helpButton());
  expect(document.querySelector(".stage")!.classList.contains("funds-below"), "room for both from 1440 px").toBe(false);
});

it("the page works when the browser refuses storage", () => {
  vi.stubGlobal("localStorage", { getItem: () => { throw new Error("refused"); }, setItem: () => { throw new Error("refused"); } });
  render(<App />);
  expect(welcome()).not.toBeNull();
  fireEvent.click(screen.getByText("Skip"));
  expect(welcome()).toBeNull();
  fireEvent.click(helpButton());
  fireEvent.click(screen.getByLabelText("Close help"));
  expect(panel()).toBeNull();
});

it("the top bar runs in the owner's order, and under 1024 px the section buttons are a bar of their own", () => {
  seen();
  render(<App />);
  const order = () => [...document.querySelectorAll("header [data-testid]")].map((el) => el.getAttribute("data-testid")).filter((id) => /^(chip-|help-open|preset-menu|share-open|theme-switch)/.test(id!));
  expect(order()).toEqual(["chip-funds", "chip-stress", "chip-settings", "help-open", "preset-menu", "share-open", "theme-switch"]);
  cleanup();
  width = 800;
  render(<App />);
  expect(order()).toEqual(["help-open", "preset-menu", "share-open", "theme-switch"]);
  expect(document.querySelector("header + nav")!.querySelectorAll("button")).toHaveLength(3);
});

const tensor = parseTensor(raw);
const n = tensor.universe.funds.length;
const only = (i: number) => tensor.universe.funds.map((_, k) => (k === i ? 1 : 0));
const old = tensor.stress.gfc2008.r.findIndex((v) => v !== null);
const young = tensor.stress.gfc2008.r.findIndex((v) => v === null);
const mixOf = (a: number, share: number) => tensor.universe.funds.map((_, k) => (k === old ? 1 - share : k === a ? share : 0));
const crisis = () => screen.getByTestId("stress-gfc2008");

it("the strip shows each crisis for both mixes and follows the selected one", () => {
  const show = (w: number[]) => <Stress tensor={tensor} wSel={w} wNow={only(old)} details={false} phone={false} open onToggle={() => undefined} shown={0} />;
  const view = render(show(only(old)));
  expect(screen.getByTestId("section-stress").getAttribute("aria-expanded")).toBe("true");
  expect(document.querySelectorAll('[data-testid^="stress-"]')).toHaveLength(3);
  const figure = `${Math.abs(tensor.stress.gfc2008.r[old]! * 100).toFixed(1)}%`;
  expect(crisis().querySelector(".big")!.textContent).toMatch(/^What this mix did: .+% \(Selected mix\)$/);
  expect(crisis().querySelector(".big")!.textContent).toContain(figure);
  expect(crisis().querySelector("strong")!.textContent).toContain("Your starting mix: ");
  expect(within(crisis()).queryByRole("button"), "nothing is missing, so nothing to explain").toBeNull();
  const other = tensor.stress.gfc2008.r.findIndex((v, i) => v !== null && i !== old && v !== tensor.stress.gfc2008.r[old]);
  view.rerender(show(only(other)));
  expect(crisis().querySelector(".big")!.textContent).toContain(`${Math.abs(tensor.stress.gfc2008.r[other]! * 100).toFixed(1)}%`);
});

it("Pricing is in the top bar and in Help, and both open the pricing page", () => {
  seen();
  render(<App />);
  expect(screen.getByTestId("pricing-link").getAttribute("href")).toBe("/pricing");
  expect(screen.getByTestId("pricing-link").textContent).toBe("Pricing");
  fireEvent.click(helpButton());
  fireEvent.click(within(within(panel()!).getByRole("list")).getByText("Go further."));
  const link = within(panel()!).getByText("See pricing");
  expect(link.getAttribute("href")).toBe("/pricing");
  const versions = link.closest("details")!;
  expect(versions.querySelector("summary")!.textContent).toBe("Free and paid versions");
  // the same words as the cards of the pricing page
  expect([...versions.querySelectorAll("strong")].map((s) => s.textContent)).toEqual(["Free now:", "$20 a year. Available in some areas.", "$100 a year. Available upon request."]);
  expect(versions.textContent).not.toMatch(/planned|not available yet|may change/i);
});

it("the title of Stress tests closes and opens the strip", () => {
  const onToggle = vi.fn();
  const show = (open: boolean) => <Stress tensor={tensor} wSel={only(old)} wNow={null} details={false} phone={false} open={open} onToggle={onToggle} shown={0} />;
  const view = render(show(true));
  const state = () => [screen.getByTestId("section-stress").getAttribute("aria-expanded"), screen.getByTestId("toggle-stress").getAttribute("aria-expanded"), document.querySelector<HTMLElement>(".crises")!.hidden];
  expect(state()).toEqual(["true", "true", false]);
  fireEvent.click(screen.getByTestId("toggle-stress"));
  expect(onToggle).toHaveBeenCalledTimes(1);
  view.rerender(show(false));
  expect(state()).toEqual(["false", "false", true]);
});

it("a figure for part of a mix is marked, with the sentence one click away; a mix that mostly did not exist has no number", () => {
  render(<Stress tensor={tensor} wSel={mixOf(young, 0.3)} wNow={only(young)} details={false} phone={false} open onToggle={() => undefined} shown={0} />);
  const missing = tensor.stress.gfc2008.r.filter((v) => v === null).length;
  expect(within(crisis()).getByText("part of the mix")).toBeTruthy();
  const note = within(crisis()).getByText(`${missing} of ${n} funds (30.0% of the mix) didn't exist yet; result is for the rest.`);
  expect(note.className, "read out, not shown").toBe("sr-only");
  const why = within(crisis()).getByRole("button");
  expect(why.getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(why);
  expect(why.getAttribute("aria-expanded")).toBe("true");
  expect(note.className).not.toBe("sr-only");
  expect(crisis().textContent).toContain("Your starting mix: not enough of it existed then to say.");
  cleanup();
  render(<Stress tensor={tensor} wSel={only(young)} wNow={null} details={false} phone open onToggle={() => undefined} shown={0} />);
  expect(crisis().textContent).toContain("Not enough of this mix existed then to say.");
  expect(crisis().textContent).not.toMatch(/\d%/);
});
