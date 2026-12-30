import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  accessAppProblems, authHeaders, benchmarkRecords, collapsedPosition, decisionDates, frontAt, isTensorBuildPost, mixStats, pacingDelayMs, parsePercent, parseTensorPostLedger, pickCells, readmeProblems,
  countAddresses, countListed, redact, rgbBasis, ruleMaxPct, sliderDomain, stressOf, universeHash, walkableColumn, diversificationText, BACKUP_PATH, LAKE_PATH, TENSOR_POST_LIMIT,
  TENSOR_POST_MARGIN_MS, type TensorLike,
} from "../e2e/smoke-lib";
import * as lib from "../e2e/smoke-lib";
import { portfolioMath } from "../src/math/portfolio";
import { parseTensor } from "../src/api/client";

const here = path.dirname(fileURLToPath(import.meta.url));
const raw = JSON.parse(fs.readFileSync(path.join(here, "..", "fixtures", "guide2017_5y.json"), "utf8"));
const tensor = raw as TensorLike;

describe("redact", () => {
  const env = { PS_GATE_SECRET: "abc123def456", PS_SHARE_TEST_RECIPIENT: "someone@example.org", TIINGO_API_KEY: "abc" };

  it("replaces secret values wherever they appear", () => {
    const out = redact("x-ps-gate: abc123def456 sent to someone@example.org (abc123def456)", env);
    expect(out).toBe("x-ps-gate: [redacted] sent to [redacted] ([redacted])");
  });

  it("replaces the value of a k= query parameter, whatever it is", () => {
    expect(redact("GET https://site.test/?k=whatever-it-is&u=tsp", {})).toBe("GET https://site.test/?k=[redacted]&u=tsp");
    expect(redact("https://site.test/?u=tsp&k=zzz#top", {})).toBe("https://site.test/?u=tsp&k=[redacted]#top");
  });

  it("leaves other text alone and ignores values too short to be secrets", () => {
    expect(redact("abc risk=0.4 link=1", env)).toBe("abc risk=0.4 link=1");
  });

  it("replaces the Access service token's Client ID and secret", () => {
    const token = { PS_ACCESS_CLIENT_ID: "fake-client-id-0123.access", PS_ACCESS_CLIENT_SECRET: "fake-client-secret-abcdef0123456789" };
    const sent = `CF-Access-Client-Id: ${token.PS_ACCESS_CLIENT_ID}, CF-Access-Client-Secret: ${token.PS_ACCESS_CLIENT_SECRET}`;
    expect(redact(sent, token)).toBe("CF-Access-Client-Id: [redacted], CF-Access-Client-Secret: [redacted]");
    expect(redact(`only the id ${token.PS_ACCESS_CLIENT_ID}`, { PS_ACCESS_CLIENT_ID: token.PS_ACCESS_CLIENT_ID })).toBe("only the id [redacted]");
  });
});

describe("authHeaders", () => {
  const GATE = "fake-gate-secret-0123456789abcdef";
  const ID = "fake-client-id-0123.access";
  const SECRET = "fake-client-secret-abcdef0123456789";
  const refusal = (env: Record<string, string | undefined>, options?: { gate?: boolean; token?: boolean }): string => {
    try {
      authHeaders(env, options);
    } catch (err) {
      return (err as Error).message;
    }
    return "";
  };

  it("sends the gate header alone when the token names are absent", () => {
    expect(authHeaders({ PS_GATE_SECRET: GATE })).toEqual({ "x-ps-gate": GATE });
  });

  it("treats blank token values as absent", () => {
    expect(authHeaders({ PS_GATE_SECRET: GATE, PS_ACCESS_CLIENT_ID: "", PS_ACCESS_CLIENT_SECRET: "   " })).toEqual({ "x-ps-gate": GATE });
  });

  it("adds both Access headers beside the gate header when both token names are present", () => {
    expect(authHeaders({ PS_GATE_SECRET: GATE, PS_ACCESS_CLIENT_ID: ` ${ID}\n`, PS_ACCESS_CLIENT_SECRET: SECRET })).toEqual({
      "x-ps-gate": GATE,
      "CF-Access-Client-Id": ID,
      "CF-Access-Client-Secret": SECRET,
    });
  });

  it.each([
    ["PS_ACCESS_CLIENT_SECRET", { PS_ACCESS_CLIENT_ID: ID }],
    ["PS_ACCESS_CLIENT_ID", { PS_ACCESS_CLIENT_SECRET: SECRET }],
    ["PS_ACCESS_CLIENT_SECRET", { PS_ACCESS_CLIENT_ID: ID, PS_ACCESS_CLIENT_SECRET: " " }],
  ])("throws naming %s when it is the one missing, and never prints a value", (missing, present) => {
    const message = refusal({ PS_GATE_SECRET: GATE, ...present });
    expect(message).toContain(missing);
    for (const value of [GATE, ID, SECRET]) expect(message).not.toContain(value);
  });

  it("refuses a half-set token whatever the call asks for, so a misconfigured file is never half used", () => {
    const half = { PS_GATE_SECRET: GATE, PS_ACCESS_CLIENT_ID: ID };
    expect(refusal(half, { token: false })).toContain("PS_ACCESS_CLIENT_SECRET");
    expect(refusal(half, { gate: false })).toContain("PS_ACCESS_CLIENT_SECRET");
  });

  it("leaves the token headers off when the call says token: false", () => {
    expect(authHeaders({ PS_GATE_SECRET: GATE, PS_ACCESS_CLIENT_ID: ID, PS_ACCESS_CLIENT_SECRET: SECRET }, { token: false })).toEqual({ "x-ps-gate": GATE });
  });

  it("sends no credential at all when the call says gate: false, unless it also asks for the token", () => {
    const full = { PS_GATE_SECRET: GATE, PS_ACCESS_CLIENT_ID: ID, PS_ACCESS_CLIENT_SECRET: SECRET };
    expect(authHeaders(full, { gate: false })).toEqual({});
    expect(authHeaders(full, { gate: false, token: true })).toEqual({ "CF-Access-Client-Id": ID, "CF-Access-Client-Secret": SECRET });
    expect(authHeaders({}, { gate: false })).toEqual({});
  });

  it("throws naming PS_GATE_SECRET when the gate header is wanted and the secret is absent or blank", () => {
    expect(refusal({})).toContain("PS_GATE_SECRET");
    expect(refusal({ PS_GATE_SECRET: "  " })).toContain("PS_GATE_SECRET");
  });
});

describe("universeHash", () => {
  it("equals the engine's hash for the same policy, in any order", () => {
    const four = ["VOO", "BND", "VNQ", "SGOV"].map((id) => ({ id }));
    expect(universeHash(four)).toBe("e0b92be3558524e3");
    expect(universeHash([...four].reverse())).toBe("e0b92be3558524e3");
    expect(universeHash([{ id: "VTI", max: 0.1 }, { id: "BND", min: 0.05 }])).toBe("7cdfb001688ed117");
  });

  it("reproduces the fixture tensor's own hash", () => {
    const ids = [...raw.universe.funds, ...raw.universe.excluded].map((f: { id: string }) => f.id);
    expect(universeHash(ids.map((id: string) => ({ id })))).toBe(raw.universe.hash);
  });
});

describe("the test's own tensor math agrees with the page's", () => {
  const math = portfolioMath(parseTensor(raw));

  it("slider domain and frontier figures", () => {
    const { sSafe, sMax } = sliderDomain(tensor);
    expect(sSafe).toBe(math.riskSliderDomain().s_safe);
    expect(sMax).toBe(math.riskSliderDomain().s_max);
    for (const s of [sSafe, 10, 23.4, sMax]) {
      const range = math.yearRange(s, 0);
      const own = frontAt(tensor, s);
      expect(Math.abs(own.low - 100 * range.low)).toBeLessThan(0.05);
      expect(Math.abs(own.typical - 100 * range.typical)).toBeLessThan(0.05);
    }
  });

  it("statistics of a mix and the line that replaced its word", () => {
    for (const j of [3, 20, 40]) {
      const own = mixStats(tensor, tensor.frontier.w[j]);
      const page = math.stats(tensor.frontier.w[j]);
      expect(own.mu).toBeCloseTo(page.mu, 12);
      expect(own.sigma).toBeCloseTo(page.sigma, 12);
      expect(own.enb).toBeCloseTo(page.enb, 9);
    }
    expect(diversificationText(3.84, 5.1)).toBe("This mix spreads risk over the equivalent of 3.8 independent bets; highest found on this portfolio: 5.1.");
    expect(Object.keys(lib)).not.toContain("wordFor");
  });

  it("stress return, coverage and the default cap rule", () => {
    expect(stressOf([0.5, 0.5], [0.1, null])).toEqual({ value: 0.1, covered: 0.5, missing: 1 });
    expect(stressOf([0.4, 0.6], [0.1, null]).value).toBeNull();
    expect(stressOf([0.25, 0.75], [0.04, -0.02]).value).toBeCloseTo(-0.005, 12);
    expect([5, 22, 23, 2].map(ruleMaxPct)).toEqual([60, 25, 25, 100]);
  });

  it("columns for the diversification checks and cells for the heatmap", () => {
    const j = walkableColumn(tensor);
    expect(Number.isInteger(j) && tensor.grid.k_div[j] >= 0 && j >= sliderDomain(tensor).sSafe).toBe(true);
    expect(collapsedPosition(tensor)).toBeNull();
    const collapsed = structuredClone(tensor);
    collapsed.grid.k_div[30] = -1;
    expect(collapsedPosition(collapsed)).toBe(30);
    const cells = pickCells(tensor);
    expect(cells.length).toBe(20);
    expect(cells.every((c) => tensor.grid.z[c.j][c.k] !== null)).toBe(true);
    expect(cells[19].q).toBeGreaterThan(cells[0].q);
  });

  it("percent parsing and the heat ramp", () => {
    expect(parsePercent("Bad six months−9.4%")).toBe(-9.4);
    expect(parsePercent("Typical six months +3.1%")).toBe(3.1);
    expect(() => parsePercent("no figure")).toThrow();
    const ramp = rgbBasis([[0, 0, 0], [10, 20, 30], [20, 40, 60], [30, 60, 90], [40, 80, 120]]);
    expect(ramp(0).map(Math.round)).toEqual([0, 0, 0]);
    expect(ramp(0.5).map(Math.round)).toEqual([20, 40, 60]);
    expect(ramp(1).map(Math.round)).toEqual([40, 80, 120]);
  });
});

describe("runbook and README rules", () => {
  it("reads the benchmark lines and the dated decision under step 3", () => {
    const runbook = [
      "## Step 3: owner decision",
      "Owner decision 2026-10-13: Tiingo data under personal use for development and testing.",
      "## Measured",
      "- 23-fund build: 41.2 s on the 48x32 grid",
      "- after the fallback: 18 seconds, NX = 32, NY = 24",
      "- six lookbacks: 95 s",
    ].join("\n");
    expect(benchmarkRecords(runbook).map((r) => [r.seconds, r.grid])).toEqual([[41.2, [48, 32]], [18, [32, 24]]]);
    expect(decisionDates(runbook)).toEqual(["2026-10-13"]);
    expect(decisionDates("personal use decided 2026-10-13")).toEqual([]);
    expect(decisionDates("### 3. Owner\npersonal use, 2026-02-31")).toEqual([]);
  });

  it("accepts a README that follows DoD 27 and names what is wrong with one that does not", () => {
    const good = [
      "# PortfolioSight",
      "Layout: portfoliosight/ web/ deploy/ scripts/ data/ docs/",
      "Commands: ruff check . && ruff format --check . && pyright . && pytest; npm run lint && npm run typecheck && npm test; scripts/smoke.sh; scripts/deploy_ks001.sh",
      `- The lake is the WSL working copy \`${LAKE_PATH}/\`;`,
      "  `/mnt/d/tft-quantile-forecaster` is only QSE's mirror of it.",
      `- R2 is canonical; \`${BACKUP_PATH}\` is the laptop backup of the bucket.`,
    ].join("\n");
    expect(readmeProblems(good)).toEqual([]);
    const bad = `${good.replace("only QSE's mirror of it", "the lake")}\n${"x\n".repeat(60)}`;
    const problems = readmeProblems(bad);
    expect(problems.some((p) => p.includes("more than 60"))).toBe(true);
    expect(problems.some((p) => p.includes("mirror"))).toBe(true);
    expect(readmeProblems("# PortfolioSight").length).toBeGreaterThan(5);
  });
});

// The site admits TENSOR_POST_LIMIT.posts tensor POSTs per address in any TENSOR_POST_LIMIT.windowMs
// (portfoliosight/api/limiter.py:10-11,27-39). `serverAdmits` is a second, independent copy of that
// sliding window; the pacing is right when a run that waits as `pacingDelayMs` says is never refused.
describe("pacing of live tensor builds", () => {
  const { posts, windowMs } = TENSOR_POST_LIMIT;

  function serverAdmits(admitted: number[], at: number): boolean {
    const inWindow = admitted.filter((t) => t > at - windowMs);
    if (inWindow.length >= posts) return false;
    admitted.push(at);
    return true;
  }

  it("does not wait while fewer than the allowance are on record", () => {
    expect(pacingDelayMs([], 1_000_000)).toBe(0);
    const some = Array.from({ length: posts - 1 }, (_, i) => 1_000_000 + i * 100);
    expect(pacingDelayMs(some, 1_000_500)).toBe(0);
  });

  it("does not count requests older than the window plus the margin", () => {
    const now = 5_000_000;
    const old = Array.from({ length: posts }, (_, i) => now - windowMs - TENSOR_POST_MARGIN_MS - 1 - i);
    expect(pacingDelayMs(old, now)).toBe(0);
  });

  it("waits until the oldest request that would make one too many has left the window, plus the margin", () => {
    const first = 2_000_000;
    const full = Array.from({ length: posts }, (_, i) => first + i * 1_000);
    const now = first + 4_500;
    // the next request needs the first to be out: it leaves at first + window + margin
    expect(pacingDelayMs(full, now)).toBe(first + windowMs + TENSOR_POST_MARGIN_MS - now);
    // two at once need the first two out
    expect(pacingDelayMs(full, now, 2)).toBe(first + 1_000 + windowMs + TENSOR_POST_MARGIN_MS - now);
  });

  it("reads the record in any order", () => {
    const stamps = [1_004_000, 1_000_000, 1_003_000, 1_001_000, 1_002_000];
    expect(pacingDelayMs(stamps, 1_004_500)).toBe(pacingDelayMs([...stamps].sort((a, b) => a - b), 1_004_500));
  });

  it("counts a request stamped at this very moment, and ignores a stamp later than now (another clock)", () => {
    const now = 7_000_000;
    // four stamped now plus one more: the allowance is full, the oldest of them leaves a window plus margin from now
    expect(pacingDelayMs(Array(posts - 1).fill(now), now)).toBe(0);
    expect(pacingDelayMs(Array(posts).fill(now), now)).toBe(windowMs + TENSOR_POST_MARGIN_MS);
    // a stamp from a clock that is ahead of ours (another boot's monotonic reading) is not a request of this window
    expect(pacingDelayMs([...Array(posts - 1).fill(now), now + 3_600_000], now)).toBe(0);
    expect(pacingDelayMs(Array(posts).fill(now + 1), now)).toBe(0);
  });

  it("refuses a batch the allowance can never hold", () => {
    expect(() => pacingDelayMs([], 0, posts + 1)).toThrow(RangeError);
    expect(() => pacingDelayMs([], 0, 0)).toThrow(RangeError);
  });

  it("a run that waits as told is never refused by the site's window, however the sends bunch up", () => {
    // A deterministic mix of quick bursts and pauses; one request or a pair at a time.
    const gaps = [0, 0, 0, 200, 0, 5_000, 0, 0, 30_000, 0, 700, 0, 0, 0, 12_000, 0, 0, 0, 0, 59_999, 0, 0, 1];
    const sentAt: number[] = [];
    const admitted: number[] = [];
    let clock = 9_000_000;
    for (let round = 0; round < 60; round++) {
      clock += gaps[round % gaps.length];
      const count = round % 7 === 3 ? 2 : 1;
      clock += pacingDelayMs(sentAt, clock, count);
      for (let k = 0; k < count; k++) {
        sentAt.push(clock);
        expect(serverAdmits(admitted, clock), `request ${admitted.length + 1} at ${clock - 9_000_000} ms`).toBe(true);
      }
    }
    expect(admitted.length).toBeGreaterThan(60);
  });

  it("without the waits the same run is refused, so the check above is not vacuous", () => {
    const admitted: number[] = [];
    const results = Array.from({ length: posts + 1 }, (_, i) => serverAdmits(admitted, 100 + i));
    expect(results).toEqual([...Array(posts).fill(true), false]);
  });

  it("parses the record: a request is stamped when it leaves and again when it is answered, and counts once at the later stamp", () => {
    const text = ["a 1000", "b 1500", "a 1800", "c 4000", "b 4100"].join("\n");
    expect(parseTensorPostLedger(`${text}\n`).sort((x, y) => x - y)).toEqual([1_800, 4_000, 4_100]);
    // a request whose worker died before the answer counts at the stamp it left with
    expect(parseTensorPostLedger("orphan 2500\n")).toEqual([2_500]);
  });

  it("skips lines of the record that are not an id and a whole number", () => {
    expect(parseTensorPostLedger("")).toEqual([]);
    expect(parseTensorPostLedger("1700000000000\n\nnot a stamp\nx 12 34\nid -5\nid 7.5\nok 9\n")).toEqual([9]);
  });

  it("counts only POSTs to /api/tensors as builds", () => {
    expect(isTensorBuildPost("POST", "https://site.test/api/tensors")).toBe(true);
    expect(isTensorBuildPost("post", "https://api.site.test/api/tensors?x=1")).toBe(true);
    expect(isTensorBuildPost("GET", "https://site.test/api/tensors")).toBe(false);
    expect(isTensorBuildPost("POST", "https://site.test/api/range")).toBe(false);
    expect(isTensorBuildPost("POST", "https://site.test/api/tensors/2026-11-15-1/abc/5y")).toBe(false);
    expect(isTensorBuildPost("POST", "https://site.test/api/share")).toBe(false);
  });
});

describe("countListed", () => {
  it("counts the distinct non-empty comma-separated entries, as scripts/cloudflare_access.py reads the lists", () => {
    expect(countListed("a.test")).toBe(1);
    expect(countListed(" a.test , b.test,,a.test ,")).toBe(2);
    expect(countListed("")).toBe(0);
    expect(countListed("  ,  ")).toBe(0);
    expect(countListed(undefined)).toBe(0);
  });
});

describe("countAddresses", () => {
  it("counts the distinct addresses of the level files, as scripts/cloudflare_access.py reads them", () => {
    expect(countAddresses("a@one.test\n")).toBe(1);
    expect(countAddresses("# a note\n\n  A@One.test\r\nb@one.test\n   # c@one.test\na@one.test", "")).toBe(2);
    expect(countAddresses("a@one.test\n", "c@one.test\nd@one.test")).toBe(3);
    expect(countAddresses("", "\n# nobody\n")).toBe(0);
  });
});

describe("accessAppProblems: the Access application against the desired state of spec 4.12", () => {
  const APEX = "site.test";
  const want = { apex: APEX, clientIds: 1, domains: 1, emails: 2 };
  const smoke = (tokens = 1) => ({
    name: "Smoke tests",
    decision: "non_identity",
    include: Array.from({ length: tokens }, (_, i) => ({ service_token: { token_id: `token-${i}` } })),
    require: [],
    exclude: [],
  });
  const testers = (extra: unknown[] = []) => ({
    name: "Testers",
    decision: "allow",
    include: [{ email_domain: { domain: "tester-domain.test" } }, { email: { email: "one@tester-domain.test" } }, { email: { email: "two@elsewhere.test" } }, ...extra],
    require: [],
    exclude: [],
  });
  const ours = (over: Record<string, unknown> = {}) => ({
    id: "app-ours",
    name: "PortfolioSight",
    type: "self_hosted",
    session_duration: "720h",
    domain: APEX,
    self_hosted_domains: [APEX],
    destinations: [{ type: "public", uri: APEX }],
    policies: [smoke(), testers()],
    ...over,
  });
  const elsewhere = (uri: string, over: Record<string, unknown> = {}) => ({ id: "app-other", name: "Another Site", type: "self_hosted", domain: uri, destinations: [{ type: "public", uri }], policies: [], ...over });
  const page = { page: 1, per_page: 1000, count: 1, total_count: 1, total_pages: 1 };
  const listing = (apps: unknown[], info: unknown = page) => ({ success: true, errors: [], messages: [], result: apps, result_info: info });
  const NEVER_PRINTED = ["tester-domain.test", "one@", "two@", "elsewhere.test", "Another Site", "other.test", APEX, "app-ours", "token-0"];

  it("passes the desired state, alone and among applications that are no business of the site's", () => {
    expect(accessAppProblems(listing([ours()]), want)).toEqual([]);
    const unrelated = [
      elsewhere("other.test"),
      elsewhere("*.other.test"),
      elsewhere("other.test/admin/*"),
      elsewhere("10.0.0.0/8", { destinations: [{ type: "private", uri: "10.0.0.0/8" }], domain: undefined }),
      elsewhere("x", { destinations: [{ type: "via_mcp_server_portal", uri: "*" }], domain: undefined }),
      elsewhere("sub.deep.other.test"),
      elsewhere("s.te.test"),
    ];
    expect(accessAppProblems(listing([unrelated[0], ours(), ...unrelated.slice(1)]), want)).toEqual([]);
  });

  it("reads the hostnames the way the runbook's readback does: destinations, then self_hosted_domains, then domain; case and scheme do not matter", () => {
    expect(accessAppProblems(listing([ours({ destinations: undefined, self_hosted_domains: undefined })]), want)).toEqual([]);
    expect(accessAppProblems(listing([ours({ destinations: [{ uri: "HTTPS://Site.Test" }], self_hosted_domains: undefined, domain: undefined })]), want)).toEqual([]);
  });

  it("passes two Client IDs during a rotation and no more", () => {
    const rotating = ours({ policies: [smoke(2), testers()] });
    expect(accessAppProblems(listing([rotating]), { ...want, clientIds: 2 })).toEqual([]);
    expect(accessAppProblems(listing([rotating]), want).join("\n")).toContain("service_token");
    expect(accessAppProblems(listing([ours()]), { ...want, clientIds: 2 }).join("\n")).toContain("service_token");
  });

  const failing: [string, unknown, string][] = [
    ["one rule more in Testers", listing([ours({ policies: [smoke(), testers([{ email: { email: "three@elsewhere.test" } }])] })]), "email"],
    ["one email_domain rule more in Testers", listing([ours({ policies: [smoke(), testers([{ email_domain: { domain: "elsewhere.test" } }])] })]), "email_domain"],
    ["a foreign include key in Testers", listing([ours({ policies: [smoke(), testers([{ everyone: {} }])] })]), "outside the allowed set"],
    ["a foreign key replacing a rule of Testers", listing([ours({ policies: [smoke(), { ...testers(), include: [{ email_domain: { domain: "tester-domain.test" } }, { email: { email: "one@tester-domain.test" } }, { ip: { ip: "198.51.100.0/24" } }] }] })]), "outside the allowed set"],
    ["a foreign key in Smoke tests", listing([ours({ policies: [{ ...smoke(), include: [{ any_valid_service_token: {} }] }, testers()] })]), "outside the allowed set"],
    ["a service token rule in Testers", listing([ours({ policies: [smoke(), testers([{ service_token: { token_id: "token-9" } }])] })]), "outside the allowed set"],
    ["a rule with two keys", listing([ours({ policies: [smoke(), { ...testers(), include: [{ email_domain: { domain: "x.test" }, everyone: {} }, { email: { email: "a@x.test" } }, { email: { email: "b@x.test" } }] }] })]), "outside the allowed set"],
    ["a third policy", listing([ours({ policies: [smoke(), testers(), { ...testers(), name: "Everyone" }] })]), "policies on the application: 3"],
    ["a single policy", listing([ours({ policies: [smoke()] })]), "policies on the application: 1"],
    ["no policies", listing([ours({ policies: undefined })]), "policies on the application: 0"],
    ["the policies in the other order", listing([ours({ policies: [testers(), smoke()] })]), "policy 1"],
    ["a policy with another name", listing([ours({ policies: [smoke(), { ...testers(), name: "Testers 2" }] })]), "policy 2"],
    ["Testers that bypasses", listing([ours({ policies: [smoke(), { ...testers(), decision: "bypass" }] })]), "decision"],
    ["Smoke tests that allows", listing([ours({ policies: [{ ...smoke(), decision: "allow" }, testers()] })]), "decision"],
    ["a require rule", listing([ours({ policies: [smoke(), { ...testers(), require: [{ email: { email: "a@x.test" } }] }] })]), "require"],
    ["an exclude rule", listing([ours({ policies: [{ ...smoke(), exclude: [{ everyone: {} }] }, testers()] })]), "exclude"],
    ["a second hostname on the application", listing([ours({ destinations: [{ type: "public", uri: APEX }, { type: "public", uri: `www.${APEX}` }], self_hosted_domains: [APEX, `www.${APEX}`] })]), "hostnames"],
    ["a path on the application's hostname", listing([ours({ destinations: [{ type: "public", uri: `${APEX}/app` }], self_hosted_domains: [], domain: `${APEX}/app` })]), "applications on the site's hostname: 0"],
    ["a non-public destination on the application", listing([ours({ destinations: [{ type: "public", uri: APEX }, { type: "private", uri: "10.0.0.0/8" }] })]), "non-public"],
    ["another type of application", listing([ours({ type: "saas" })]), "type"],
    ["a day's session", listing([ours({ session_duration: "24h" })]), "session_duration"],
    ["no session length", listing([ours({ session_duration: undefined })]), "session_duration"],
    ["no application on the apex", listing([elsewhere("other.test")]), "applications on the site's hostname: 0"],
    ["an empty account", listing([]), "applications on the site's hostname: 0"],
    ["two applications on the apex", listing([ours(), ours({ id: "app-two", name: "Copy" })]), "applications on the site's hostname: 2"],
    ["a wildcard application elsewhere in the account", listing([ours(), elsewhere("*.test")]), "cover"],
    ["a catch-all application elsewhere in the account", listing([ours(), elsewhere("*")]), "cover"],
    ["a wildcard under the apex", listing([ours(), elsewhere(`*.${APEX}`)]), "cover"],
    ["a pattern with a single-character wildcard that matches the apex", listing([ours(), elsewhere("s?te.test")]), "cover"],
    ["an application on www", listing([ours(), elsewhere(`www.${APEX}`)]), "cover"],
    ["an application on the api host", listing([ours(), elsewhere(`api.${APEX}`)]), "cover"],
    ["an application on a path of the apex", listing([ours(), elsewhere(`${APEX}/private`)]), "cover"],
    ["a wildcard application through its older fields", listing([ours(), elsewhere("x", { destinations: undefined, self_hosted_domains: ["*.test"], domain: undefined })]), "cover"],
    ["more than one page", listing([ours()], { ...page, total_pages: 2 }), "single page"],
    ["no page count", { ...listing([ours()]), result_info: undefined }, "single page"],
    ["a failed answer", { ...listing([ours()]), success: false }, "not a successful listing"],
    ["no result list", { success: true, result_info: page }, "not a successful listing"],
    ["an answer that is not an object", "<html>", "not a successful listing"],
    ["null", null, "not a successful listing"],
  ];

  it.each(failing)("fails on %s", (_what, input, keyword) => {
    const problems = accessAppProblems(input, want);
    expect(problems.length, "at least one problem").toBeGreaterThanOrEqual(1);
    expect(problems.join("\n")).toContain(keyword);
  });

  it("accepts one application for exactly the pricing page and its form, open to everyone, and nothing near it", () => {
    const paths = [`${APEX}/pricing`, `${APEX}/api/access-requests`];
    const open = (uris = paths, extra: Record<string, unknown> = {}) => ({
      name: "PortfolioSight public",
      type: "self_hosted",
      domain: uris[0],
      self_hosted_domains: uris,
      destinations: uris.map((uri) => ({ type: "public", uri })),
      policies: [{ name: "PortfolioSight public pages", decision: "bypass", include: [{ everyone: {} }], require: [], exclude: [] }],
      ...extra,
    });
    expect(accessAppProblems(listing([ours(), open()]), want)).toEqual([]);
    for (const wrong of [open([...paths, `${APEX}/x`]), open([paths[0]]), open([paths[0], `${APEX}/api`]), open(paths, { policies: [] })]) {
      expect(accessAppProblems(listing([ours(), wrong]), want).join("\n")).toContain("beyond its exact hostname");
    }
    expect(accessAppProblems(listing([ours(), open(), open()]), want).join("\n"), "one, not two").toContain("beyond its exact hostname");
  });

  it("fails on a count of tester rules that is not the env file's", () => {
    expect(accessAppProblems(listing([ours()]), { ...want, domains: 2 }).join("\n")).toContain("email_domain");
    expect(accessAppProblems(listing([ours()]), { ...want, emails: 1 }).join("\n")).toContain("email");
    expect(accessAppProblems(listing([ours()]), { ...want, domains: 0 }).join("\n")).toContain("email_domain");
  });

  it("fails when the env file names no tester domain and no address, whatever the account holds", () => {
    const empty = ours({ policies: [smoke(), { ...testers(), include: [] }] });
    expect(accessAppProblems(listing([empty]), { ...want, domains: 0, emails: 0 }).join("\n")).toContain("no tester domain");
  });

  it("names counts and fixed words only: no address, domain, name or id from the account", () => {
    const hostile = [
      ...failing.map(([, input]) => input),
      listing([ours({ type: "saas", session_duration: "1h", policies: [testers([{ email: { email: "leak@elsewhere.test" } }]), smoke(), { name: "Another Site", decision: "x", include: [{ email: { email: "leak2@elsewhere.test" } }] }] }), elsewhere("other.test/x"), elsewhere("*.test", { name: "Another Site" })]),
    ];
    for (const input of hostile) {
      const printed = accessAppProblems(input, want).join("\n");
      for (const secret of [...NEVER_PRINTED, "leak@", "leak2@", "Copy"]) expect(printed, `a problem names ${secret}`).not.toContain(secret);
    }
  });
});
