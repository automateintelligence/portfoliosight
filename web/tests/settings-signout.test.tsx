// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, expect, it } from "vitest";
import { parseTensor } from "../src/api/client";
import { ShareDialog } from "../src/controls/ShareDialog";
import { plain } from "../src/copy";
import { Settings } from "../src/sections/Settings";

// Tester login (otp-login spec 4.4, 4.8, 8): "Sign out" and the share hint follow the login
// state the page reads from /api/tier; with the login off the page is as it was.

const here = path.dirname(fileURLToPath(import.meta.url));
const fixture = JSON.parse(fs.readFileSync(path.join(here, "..", "fixtures", "guide2017_5y.json"), "utf8"));
const noop = () => undefined;

afterEach(cleanup);

function show(login?: "off" | "access") {
  const tensor = parseTensor(fixture);
  render(<Settings tensor={tensor} lookback="5y" ghosts={[]} caps={[]} unavailable={{}} details={false} busy={false} problem={null} adminMenuMax={null} showNoLimits login={login} onLookback={noop} onGhost={noop} onCaps={noop} onNoLimitsLine={noop} onShare={noop} />);
}

it("shows Sign out, to Cloudflare's logout, only when the login is on", () => {
  show("access");
  const link = screen.getByRole("link", { name: "Sign out" });
  expect(link.getAttribute("href")).toBe("/cdn-cgi/access/logout");
  cleanup();
  show("off");
  expect(screen.queryByRole("link", { name: "Sign out" })).toBeNull();
  expect(screen.queryByText("Sign out")).toBeNull();
  cleanup();
  show();
  expect(screen.queryByText("Sign out")).toBeNull();
});

it("the share hint speaks of signing in only when the login is on", () => {
  const dialog = (privatePreview: boolean, login?: "off" | "access") =>
    render(<ShareDialog open url="https://portfoliosight.ai/" privatePreview={privatePreview} login={login} onClose={noop} />);
  dialog(true, "access");
  expect(screen.getByText(plain.shareLogin)).toBeTruthy();
  expect(screen.queryByText(plain.sharePreview)).toBeNull();
  cleanup();
  for (const login of ["off", undefined] as const) {
    dialog(true, login);
    expect(screen.getByText(plain.sharePreview)).toBeTruthy();
    expect(screen.queryByText(plain.shareLogin)).toBeNull();
    cleanup();
  }
  dialog(false, "off");
  expect(screen.queryByText(plain.sharePreview)).toBeNull();
  expect(screen.queryByText(plain.shareLogin)).toBeNull();
});
