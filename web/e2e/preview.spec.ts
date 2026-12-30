// Private preview (spec 9.6, A-PS-61): while the site runs on personal-use data, nobody without
// the gate secret gets a page or any data. The gate secret travels in the `x-ps-gate` header only:
// the `?k=` link and the `ps_preview` cookie were retired (otp-login spec 4.6, 7 step 9), so no
// test here opens a keyed link or sets a cookie, and none tries to pass Cloudflare's human check:
// that leg is the owner's own browser check, H-PS-01.
//
// With the tester login on (spec 2026-11-15, 4.7 and 6.3) the cases below it also check what a
// request without the Access service token gets, that the deployed Worker and the Access
// application are what the repository says, and they send the service token beside the gate
// header on the site's own hosts. No test enters a code.
import fs from "node:fs";
import path from "node:path";
import { WEB, accessAppProblems, countAddresses, countListed, env, expect, redact, run, test } from "./helpers";

const VAR = "PS_PRIVATE_PREVIEW";
const LOGIN = "PS_LOGIN";
const VERSION_ID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/;

/** JSONC to JSON: comments and trailing commas out, strings untouched. */
function stripJsonc(text: string): string {
  let out = "";
  let inString = false;
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (inString) {
      out += char;
      if (char === "\\") out += text[++i] ?? "";
      else if (char === '"') inString = false;
    } else if (char === '"') {
      inString = true;
      out += char;
    } else if (text.startsWith("//", i)) {
      while (i < text.length && text[i] !== "\n") i++;
      out += "\n";
    } else if (text.startsWith("/*", i)) {
      const end = text.indexOf("*/", i + 2);
      i = end < 0 ? text.length : end + 1;
    } else out += char;
  }
  return out.replace(/,(\s*[}\]])/g, "$1");
}

/** The committed Worker configuration, read the way the file is written (JSONC). */
function committedConfig(): { name: string; vars: Record<string, string> } {
  return JSON.parse(stripJsonc(fs.readFileSync(path.join(WEB, "wrangler.jsonc"), "utf8"))) as { name: string; vars: Record<string, string> };
}


function wrangler(args: string[]) {
  return run(path.join(WEB, "node_modules", ".bin", "wrangler"), args, { cwd: WEB, env: { CI: "1", WRANGLER_SEND_METRICS: "false", NO_COLOR: "1", FORCE_COLOR: "0" }, timeoutMs: 180_000 });
}

/** The value of the plain-text variable `name` in the active version of the deployed Worker, read with wrangler. */
function deployedVar(name: string): string {
  env("CLOUDFLARE_API_TOKEN");
  env("CLOUDFLARE_ACCOUNT_ID");
  const listing = wrangler(["deployments", "list", "--json"]);
  expect(listing.status, `wrangler deployments list: ${listing.stderr.slice(-400)}`).toBe(0);
  const deployments = JSON.parse(listing.stdout) as { created_on: string; versions: { version_id: string; percentage: number }[] }[];
  expect(deployments.length, "deployments of the Worker").toBeGreaterThanOrEqual(1);
  const newest = [...deployments].sort((a, b) => a.created_on.localeCompare(b.created_on)).pop()!;
  const active = [...newest.versions].sort((a, b) => a.percentage - b.percentage).pop()!;
  expect(active.version_id).toMatch(VERSION_ID);
  expect(active.percentage, "the newest deployment serves one version").toBe(100);

  const view = wrangler(["versions", "view", active.version_id, "--json"]);
  expect(view.status, `wrangler versions view: ${view.stderr.slice(-400)}`).toBe(0);
  const bindings: { name?: string; text?: string; value?: string }[] = [];
  const walk = (node: unknown): void => {
    if (Array.isArray(node)) node.forEach(walk);
    else if (node !== null && typeof node === "object") {
      const item = node as { name?: string; text?: string; value?: string };
      if (item.name === name) bindings.push(item);
      Object.values(node).forEach(walk);
    }
  };
  walk(JSON.parse(view.stdout));
  expect(bindings.length, `the ${name} binding of the active version`).toBe(1);
  return String(bindings[0].text ?? bindings[0].value);
}

test("private preview is on in the committed config and in the deployed Worker", async () => {
  const config = committedConfig();
  expect(config.name).toBe("portfoliosight");
  expect(config.vars[VAR], `vars.${VAR} in web/wrangler.jsonc`).toBe("1");
  expect(deployedVar(VAR), `the deployed ${VAR}`).toBe("1");
});

test("private preview: without the gate secret no path gives a page or data", async ({ site }) => {
  // Control, and the only use of the secret here: learn a real tensor address to ask for without it.
  const presets = (await site.json("/api/presets")) as { presets: { id: string; lookbacks: Record<string, { url: string }> }[] };
  const tensor = presets.presets.find((preset) => preset.id === "guide2017")!.lookbacks["5y"].url;
  expect(tensor).toMatch(/^\/api\/tensors\/[^/]+\/[0-9a-f]{16}\/5y$/);
  expect((await site.get(tensor)).status(), "with the secret the tensor is there").toBe(200);

  for (const where of ["/index.html", "/login", "/admin/requests", "/api/presets", "/api/symbols", "/api/health", tensor]) {
    const answer = await site.get(where, { gate: false });
    const text = await answer.text();
    const what = redact(`GET ${where} without the secret`);
    expect(answer.status(), what).toBe(403);
    const challenged = answer.headers()["cf-mitigated"] === "challenge";
    expect(challenged || text.includes("private preview"), `${what}: Cloudflare's challenge or the preview page`).toBe(true);
    expect(answer.headers()["x-ps-source"], `${what}: no data source header`).toBeUndefined();
    expect(answer.headers()["set-cookie"] ?? "", `${what}: no preview cookie is handed out`).not.toContain("ps_preview");
    expect(text, `${what}: no page`).not.toContain("chart-canvas");
    let parsed: unknown = null;
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
    expect(parsed, `${what}: no JSON body`).toBeNull();
  }

  // A wrong secret is no better than none.
  const wrong = await site.get("/api/presets", { gate: false });
  expect(wrong.status()).toBe(403);
  const refused = await fetch(`${site.origin}/api/presets`, { headers: { "x-ps-gate": "0".repeat(48) }, redirect: "manual" });
  expect(refused.status, "a wrong gate header").toBe(403);
  expect(refused.headers.get("x-ps-source")).toBeNull();
});

// ── The tester login (spec 2026-11-15, 6.3) ──────────────────────────────────

test("with the gate header and no token, the login page answers", async ({ site }) => {
  for (const where of ["/login", "/api", "/api/presets", "/api/tier", "/admin", "/admin/requests"]) {
    const answer = await site.get(where, { token: false });
    const what = redact(`GET ${where} with the gate header and no token`);
    expect(answer.status(), what).toBe(302);
    const login = new URL(answer.headers()["location"] ?? "", site.origin);
    expect(login.hostname.endsWith(".cloudflareaccess.com"), `${what}: the redirect goes to Cloudflare's login page`).toBe(true);
    expect(answer.headers()["x-ps-source"], `${what}: no data source header`).toBeUndefined();
    expect(await answer.text(), `${what}: no page`).not.toContain("chart-canvas");
  }
});

test("the landing page, the pricing page and its form are open to everyone, and nothing beside them is", async ({ site }) => {
  // no browser check in front of the public pages: link previews and search engines read them
  for (const where of ["/", "/pricing", "/landing-chart.png", "/landing-chart-phone.png"]) {
    expect((await site.get(where, { gate: false })).status(), `GET ${where} as any visitor`).toBe(200);
  }
  expect((await site.post("/request-access", {}, { gate: false })).status(), "the form keeps the browser check").toBe(403);
  for (const [where, text] of [["/", "Sign In"], ["/pricing", "Request access"]]) {
    const page = await site.get(where, { token: false });
    expect(page.status(), `GET ${where} without a login`).toBe(200);
    const html = await page.text();
    expect(html).toContain(text);
    expect(html, "not the app").not.toContain("/assets/");
  }
  expect((await site.get("/landing-chart.png", { token: false })).status(), "the landing page's picture").toBe(200);
  // Not the form's kind of body: the Worker itself refuses it, so it proves the door and stores nothing.
  const form = await site.post("/request-access", {}, { token: false });
  expect(form.status(), "POST /request-access with JSON and without a login").toBe(415);
  for (const where of ["/index.html", "/favicon.svg", "/pricing/x", "/request-access", "/api/symbols", "/admin/requests"]) {
    expect((await site.get(where, { token: false })).status(), `GET ${where} without a login`).not.toBe(200);
  }
});

test("with the header and the token, the site answers", async ({ site }) => {
  env("PS_ACCESS_CLIENT_ID");
  env("PS_ACCESS_CLIENT_SECRET");
  const answer = await site.get("/api/presets");
  const what = "GET /api/presets with the gate header and the token";
  expect(answer.status(), what).toBe(200);
  expect(answer.headers()["x-ps-source"], `${what}: the data source header`).toBeTruthy();
});

test("the deployed PS_LOGIN equals the committed one", async () => {
  const committed = committedConfig().vars[LOGIN];
  expect(deployedVar(LOGIN), `the deployed ${LOGIN}, the committed one being ${committed}`).toBe(committed);
});

test("the Access app is on the apex only, with the two policies and a month's session", async ({ site }) => {
  // Reads the account's applications with the account token; the policies' Client ID and the tester domains
  // come from the same settings file, and the addresses from the same two level files, as the script that
  // wrote them (spec 4.12; access levels spec 2). Nothing is written.
  env("PS_ACCESS_CLIENT_ID");
  const lists = env("PS_ACCESS_LISTS_DIR");
  const answer = await fetch(`${env("CLOUDFLARE_API_BASE")}/accounts/${env("CLOUDFLARE_ACCOUNT_ID")}/access/apps?per_page=1000`, {
    headers: { authorization: `Bearer ${env("CLOUDFLARE_API_TOKEN")}` },
  });
  expect(answer.status, "reading the account's Access applications").toBe(200);
  let listing: unknown = null;
  try {
    listing = JSON.parse(await answer.text());
  } catch {
    listing = null;
  }
  const problems = accessAppProblems(listing, {
    apex: new URL(site.origin).hostname,
    clientIds: process.env.PS_ACCESS_CLIENT_ID_NEXT?.trim() ? 2 : 1,
    domains: countListed(process.env.PS_ACCESS_DOMAINS),
    emails: countAddresses(...["testers.txt", "full.txt"].map((name) => fs.readFileSync(path.join(lists, name), "utf8"))),
  });
  // Counts and fixed words only; the account holds other people's addresses, and none is ever printed.
  expect(problems.map((problem) => redact(problem)), "differences between the Access application and its desired state").toEqual([]);
});
