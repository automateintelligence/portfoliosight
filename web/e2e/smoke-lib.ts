// Pure helpers for the production smoke tests: redaction, the test's own reading of a tensor
// (spec 4.6, 4.9, 4.10, 6), the heat ramp, and the runbook and README rules. Nothing here touches
// a browser or the network, so web/tests/smoke-lib.test.ts can check it under vitest.
import { createHash } from "node:crypto";

// ── Redaction (run rule 15) ──────────────────────────────────────────────────

/** Credentials whose values must never reach test output, plus the one private address. */
export const SECRET_NAMES = [
  "PS_GATE_SECRET",
  "CLOUDFLARE_API_TOKEN",
  "CLOUDFLARE_R2_ACCESS_KEY_ID",
  "CLOUDFLARE_R2_SECRET_ACCESS_KEY",
  "TIINGO_API_KEY",
  "MAILCHANNELS_API_KEY",
  "MAILCHANNELS_DKIM_PRIVATE_KEY",
  "PS_SHARE_TEST_RECIPIENT",
  "PS_ACCESS_CLIENT_ID",
  "PS_ACCESS_CLIENT_SECRET",
] as const;

export const REDACTED = "[redacted]";

/** `text` with every secret value and every `k=` query value replaced by "[redacted]". */
export function redact(text: string, env: Record<string, string | undefined> = process.env): string {
  let out = text;
  const values = SECRET_NAMES.map((name) => (env[name] ?? "").trim())
    .filter((value) => value.length >= 4)
    .sort((a, b) => b.length - a.length);
  for (const value of values) out = out.split(value).join(REDACTED);
  return out.replace(/([?&]k=)[^&#\s"'<>)]*/g, `$1${REDACTED}`);
}

// ── The headers a request to the site carries (spec 4.7) ─────────────────────

export const GATE_HEADER = "x-ps-gate";
export const ACCESS_ID_HEADER = "CF-Access-Client-Id";
export const ACCESS_SECRET_HEADER = "CF-Access-Client-Secret";

/**
 * The credentials a request to the site's own hosts carries: the gate header, and beside it the
 * Access service token's two headers when both of its settings are present. `gate: false` leaves
 * the gate header off, and with it the token (`token` defaults to `gate`): a request that is to
 * carry no credential carries none. `token: false` leaves the token off and keeps the gate. A
 * token with only one of its two settings is a misconfiguration and throws, naming the missing
 * variable and never a value, whatever the call asks for; so does a wanted gate secret that is absent.
 */
export function authHeaders(env: Record<string, string | undefined>, options: { gate?: boolean; token?: boolean } = {}): Record<string, string> {
  const gate = options.gate ?? true;
  const token = options.token ?? gate;
  const value = (name: string): string => (env[name] ?? "").trim();
  const id = value("PS_ACCESS_CLIENT_ID");
  const secret = value("PS_ACCESS_CLIENT_SECRET");
  if (id && !secret) throw new Error("PS_ACCESS_CLIENT_SECRET is not set although PS_ACCESS_CLIENT_ID is; set both or neither");
  if (secret && !id) throw new Error("PS_ACCESS_CLIENT_ID is not set although PS_ACCESS_CLIENT_SECRET is; set both or neither");
  const out: Record<string, string> = {};
  if (gate) {
    const gateSecret = value("PS_GATE_SECRET");
    if (!gateSecret) throw new Error("PS_GATE_SECRET is not set (scripts/smoke.sh loads it from the settings file)");
    out[GATE_HEADER] = gateSecret;
  }
  if (token && id) {
    out[ACCESS_ID_HEADER] = id;
    out[ACCESS_SECRET_HEADER] = secret;
  }
  return out;
}

// ── Universe hash (spec 6, A-PS-29) ──────────────────────────────────────────

export type FundPolicy = { id: string; min?: number | null; max?: number | null };

/** Canonical JSON: keys sorted, no whitespace, `null` for defaults. */
export function canonical(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  const obj = value as Record<string, unknown>;
  return `{${Object.keys(obj).sort().map((key) => `${JSON.stringify(key)}:${canonical(obj[key])}`).join(",")}}`;
}

/** sha256(canonical({"schema": 2, "funds": [{"id", "min", "max"} sorted by id]})), first 16 hex. */
export function universeHash(funds: FundPolicy[]): string {
  const sorted = funds
    .map((fund) => ({ id: fund.id, min: fund.min ?? null, max: fund.max ?? null }))
    .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return createHash("sha256").update(canonical({ schema: 2, funds: sorted }), "utf8").digest("hex").slice(0, 16);
}

// ── The test's own reading of a tensor ───────────────────────────────────────

export type TensorLike = {
  asof: string;
  generation: string;
  enb_ref: number;
  mu_s: number[];
  cov: number[][];
  torsion_inv_t: number[][];
  torsion_lambda: number[];
  lookback: { id: string };
  universe: { hash: string; funds: { id: string; last_close?: number | null }[]; excluded?: { id: string; reason: string }[] };
  bounds: { requested: { min: number | null; max: number | null }[]; min: number[]; max: number[] };
  frontier: { x: number[]; y: number[]; w: number[][]; s_safe: number; range: { bad: number[]; typical: number[]; good: number[] } };
  ladder: { w: number[][][]; range: { bad: number[][]; typical: number[][]; good: number[][] } };
  frontier_curve: { sigma: number[]; mu: number[] };
  frontier_uncapped: { sigma: number[]; mu: number[] };
  grid: { y: number[]; z: (number | null)[][]; w: (number[] | null)[][]; k_div: number[]; y_div: number[]; w_div: number[][] };
  stress: Record<string, { label: string; r: (number | null)[] }>;
};

const SUBSTEPS = 8;
const RANGE_Z = 1.96;

export const lerp = (arr: number[], pos: number): number => {
  const i = Math.min(Math.max(0, Math.floor(pos)), arr.length - 2);
  const f = pos - i;
  return (1 - f) * arr[i] + f * arr[i + 1];
};

/** Signed percent in a text such as "Bad year −9.4%" → −9.4 (percentage points). */
export function parsePercent(text: string, what = "text"): number {
  const m = text.replace(/[−–]/g, "-").match(/([+-]?)\s?(\d[\d,]*(?:\.\d+)?)\s*%/);
  if (!m) throw new Error(`${what}: no percent value in "${text}"`);
  return (m[1] === "-" ? -1 : 1) * Number(m[2].replace(/,/g, ""));
}

/** The bell-curve figure of a mix with yearly (mu, sigma), in percentage points: mu -+ 1.96 sigma. */
export function bellCurvePct(mu: number, sigma: number): { low: number; mid: number; high: number } {
  return { low: 100 * (mu - RANGE_Z * sigma), mid: 100 * mu, high: 100 * (mu + RANGE_Z * sigma) };
}

/** One-year figures (bad / typical / good year) of column `j`'s ladder level `level`, in percentage points (spec 4.9). */
export function levelRangePct(tensor: TensorLike, j: number, level: number): { low: number; typical: number; high: number } {
  const r = tensor.ladder.range;
  return { low: 100 * r.bad[j][level], typical: 100 * r.typical[j][level], high: 100 * r.good[j][level] };
}

/** The frontier mix at position `s`: risk and return off `frontier_curve`, the one-year figures blended between the two nodes. */
export function frontAt(tensor: TensorLike, s: number) {
  const sigma = lerp(tensor.frontier_curve.sigma, s * SUBSTEPS);
  const mu = lerp(tensor.frontier_curve.mu, s * SUBSTEPS);
  const r = tensor.frontier.range;
  return { sigma, mu, low: 100 * lerp(r.bad, s), typical: 100 * lerp(r.typical, s), high: 100 * lerp(r.good, s) };
}

/**
 * Whether the portfolio's limits change its frontier, so the page draws the "No limits" line (the
 * rule of `limitsBind` in web/src/math/view.ts): the frontier with every limit lifted ends at a
 * different risk (by more than 1e-6), or earns more than the drawn frontier (by more than 1e-4)
 * at some node's risk.
 */
export function limitsBind(tensor: TensorLike): boolean {
  const free = tensor.frontier_uncapped;
  const { x, y } = tensor.frontier;
  if (free.sigma.length === 0 || x.length === 0) return false;
  if (Math.abs(free.sigma[0] - x[0]) > 1e-6 || Math.abs(free.sigma[free.sigma.length - 1] - x[x.length - 1]) > 1e-6) return true;
  const freeMuAt = (sigma: number): number => {
    if (sigma <= free.sigma[0]) return free.mu[0];
    for (let i = 1; i < free.sigma.length; i++) {
      if (free.sigma[i] >= sigma) {
        const span = free.sigma[i] - free.sigma[i - 1];
        const f = span > 0 ? (sigma - free.sigma[i - 1]) / span : 0;
        return (1 - f) * free.mu[i - 1] + f * free.mu[i];
      }
    }
    return free.mu[free.mu.length - 1];
  };
  return x.some((sigma, j) => freeMuAt(sigma) - y[j] > 1e-4);
}

/** The risk slider's domain: from the tensor's `frontier.s_safe` (the engine's rule, spec 4.9) to the last column. */
export function sliderDomain(tensor: TensorLike): { sSafe: number; sMax: number } {
  return { sSafe: tensor.frontier.s_safe, sMax: tensor.frontier.x.length - 1 };
}

/** Yearly return, yearly risk and ENB (minimum torsion, spec 4.6) of weights `w`. */
export function mixStats(tensor: TensorLike, w: number[]): { mu: number; sigma: number; enb: number } {
  const n = w.length;
  let mu = 0;
  let variance = 0;
  for (let i = 0; i < n; i++) {
    mu += tensor.mu_s[i] * w[i];
    for (let k = 0; k < n; k++) variance += w[i] * tensor.cov[i][k] * w[k];
  }
  let entropy = 0;
  for (let i = 0; i < n; i++) {
    let exposure = 0;
    for (let k = 0; k < n; k++) exposure += tensor.torsion_inv_t[i][k] * w[k];
    const share = (tensor.torsion_lambda[i] * exposure * exposure) / variance;
    if (share > 0) entropy -= share * Math.log(share);
  }
  return { mu, sigma: Math.sqrt(variance), enb: Math.exp(entropy) };
}

/** The diversification line a mix shows in place of a grade word (spec 3.6, owner direction 2026-11-11). */
export function diversificationText(enb: number, enbRef: number): string {
  return `This mix spreads risk over the equivalent of ${enb.toFixed(1)} independent bets; highest found on this portfolio: ${enbRef.toFixed(1)}.`;
}

/** A mix's return over one stress window (spec 4.10); `value` is null below half coverage. */
export function stressOf(w: number[], r: (number | null)[]): { value: number | null; covered: number; missing: number } {
  let total = 0;
  let held = 0;
  let gained = 0;
  for (let i = 0; i < w.length; i++) {
    total += w[i];
    const ri = r[i];
    if (typeof ri === "number") {
      held += w[i];
      gained += w[i] * ri;
    }
  }
  const covered = total > 0 ? held / total : 0;
  return { value: covered >= 0.5 ? gained / held : null, covered, missing: r.filter((v) => v === null).length };
}

/** Default per-fund ceiling in percent: clamp(3/N, 25%, 100%) (spec 4.4). */
export const ruleMaxPct = (n: number): number => 100 * Math.min(1, Math.max(0.25, 3 / Math.max(1, n)));

/** An integer column inside the slider domain whose ladder has room to walk, nearest the middle. */
export function walkableColumn(tensor: TensorLike): number {
  const { sSafe, sMax } = sliderDomain(tensor);
  const middle = (sSafe + sMax) / 2;
  const spans = tensor.frontier.y.map((y, j) => (tensor.grid.k_div[j] < 0 ? 0 : y - tensor.grid.y_div[j]));
  const widest = Math.max(...spans);
  const usable = spans.map((span, j) => ({ j, span })).filter(({ j, span }) => j >= Math.ceil(sSafe) && j <= sMax && span >= 0.5 * widest && span > 0);
  if (usable.length === 0) throw new Error("no column of this tensor has a diversification ladder inside the risk slider's domain");
  usable.sort((a, b) => Math.abs(a.j - middle) - Math.abs(b.j - middle));
  return usable[0].j;
}

/** A position inside the slider domain where every contributing ladder is collapsed, or null. */
export function collapsedPosition(tensor: TensorLike): number | null {
  const { sSafe, sMax } = sliderDomain(tensor);
  const k = tensor.grid.k_div;
  for (let j = Math.ceil(sSafe); j <= sMax; j++) if (k[j] < 0) return j;
  for (let j = Math.floor(sSafe); j < sMax; j++) {
    if (k[j] < 0 && k[j + 1] < 0) {
      const s = Math.max(j + 0.5, sSafe);
      if (s < j + 1) return s;
    }
  }
  return null;
}

// ── Heat ramp (spec 8) ───────────────────────────────────────────────────────

export type Rgb = [number, number, number];

/** d3-interpolate's interpolateRgbBasis, written out: a uniform cubic B-spline per channel. */
export function rgbBasis(colors: Rgb[]): (t: number) => Rgb {
  const n = colors.length - 1;
  const channel = (c: number) => (tIn: number) => {
    let t = tIn;
    let i: number;
    if (t <= 0) {
      t = 0;
      i = 0;
    } else if (t >= 1) {
      t = 1;
      i = n - 1;
    } else i = Math.floor(t * n);
    const v1 = colors[i][c];
    const v2 = colors[i + 1][c];
    const v0 = i > 0 ? colors[i - 1][c] : 2 * v1 - v2;
    const v3 = i < n - 1 ? colors[i + 2][c] : 2 * v2 - v1;
    const t1 = (t - i / n) * n;
    const t2 = t1 * t1;
    const t3 = t2 * t1;
    return ((1 - 3 * t1 + 3 * t2 - t3) * v0 + (4 - 6 * t2 + 3 * t3) * v1 + (1 + 3 * t1 + 3 * t2 - 3 * t3) * v2 + t3 * v3) / 6;
  };
  const ch = [channel(0), channel(1), channel(2)];
  return (t: number) => [ch[0](t), ch[1](t), ch[2](t)];
}

export const channelDistance = (p: number[], q: number[]): number => Math.max(Math.abs(p[0] - q[0]), Math.abs(p[1] - q[1]), Math.abs(p[2] - q[2]));

export type Cell = { j: number; k: number; q: number; qMin: number; qMax: number };

/**
 * `count` feasible cells spread over Z / enb_ref. A cell qualifies when its 3 × 3 neighbourhood
 * is feasible and it sits two rows under the frontier, so a sample at its centre cannot touch the
 * frontier stroke or an empty cell.
 */
export function pickCells(tensor: TensorLike, count = 20): Cell[] {
  const NX = tensor.frontier.x.length;
  const NY = tensor.grid.y.length;
  const z = tensor.grid.z;
  const cells: Cell[] = [];
  for (let j = 1; j < NX - 1; j++) {
    for (let k = 1; k < NY - 2; k++) {
      if (tensor.grid.y[k + 2] > Math.min(tensor.frontier.y[j - 1], tensor.frontier.y[j])) continue;
      const around: (number | null)[] = [];
      for (let dj = -1; dj <= 1; dj++) for (let dk = -1; dk <= 1; dk++) around.push(z[j + dj][k + dk] ?? null);
      if (around.some((v) => v === null)) continue;
      const values = around as number[];
      cells.push({ j, k, q: (z[j][k] as number) / tensor.enb_ref, qMin: Math.min(...values) / tensor.enb_ref, qMax: Math.max(...values) / tensor.enb_ref });
    }
  }
  if (cells.length < count) throw new Error(`this tensor has only ${cells.length} interior feasible cells; ${count} are needed`);
  cells.sort((a, b) => a.q - b.q);
  return Array.from({ length: count }, (_, i) => cells[Math.round((i * (cells.length - 1)) / (count - 1))]);
}

// ── Runbook and docs rules (DoD 27, 29, 30) ──────────────────────────────────

const SECONDS_RE = /(?<![\w.])(\d+(?:\.\d+)?)\s*(?:seconds|second|secs|sec|s)\b/i;
const GRID_RE = /(?<!\d)(48|32)\s*[x×]\s*(32|24)(?!\d)|NX\s*=\s*(48|32)\b.*?NY\s*=\s*(32|24)\b/i;

/** Every runbook line that carries both a duration in seconds and a grid size, in file order. */
export function benchmarkRecords(runbook: string): { seconds: number; grid: [number, number]; line: string }[] {
  const records = [];
  for (const line of runbook.split(/\r?\n/)) {
    const grid = GRID_RE.exec(line);
    if (!grid) continue;
    const rest = `${line.slice(0, grid.index)} ${line.slice(grid.index + grid[0].length)}`;
    const seconds = SECONDS_RE.exec(rest);
    if (!seconds) continue;
    const nx = Number(grid[1] ?? grid[3]);
    const ny = Number(grid[2] ?? grid[4]);
    records.push({ seconds: Number(seconds[1]), grid: [nx, ny] as [number, number], line: line.trim() });
  }
  return records;
}

const DECISION_RE = /personal use.*?(2026-\d{2}-\d{2})|(2026-\d{2}-\d{2}).*personal use/i;
const STEP3_RE = /\bstep\s*3\b|§\s*9\.5|^\s*(?:#{1,6}\s*)?(?:[-*]\s*)?3[.)]\s/i;

/** Dates of the runbook lines that record the personal-use decision under the step 3 heading. */
export function decisionDates(runbook: string): string[] {
  const found: string[] = [];
  let underStep3 = false;
  for (const line of runbook.split(/\r?\n/)) {
    if (STEP3_RE.test(line)) underStep3 = true;
    const match = DECISION_RE.exec(line);
    if (!match || !underStep3) continue;
    const iso = match[1] ?? match[2];
    const parsed = new Date(`${iso}T00:00:00Z`);
    if (!Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === iso) found.push(iso);
  }
  return found;
}

export const LAKE_PATH = "~/tft-quantile-forecaster/data/tft/raw/eodhd/datalake_us_core";
export const BACKUP_PATH = "/mnt/d/portfoliosight-data";

/** What DoD 27 asks of README.md; an empty list means it complies. */
export function readmeProblems(text: string): string[] {
  const problems: string[] = [];
  const lines = text.split(/\r?\n/);
  if (lines[lines.length - 1] === "") lines.pop();
  if (lines.length > 60) problems.push(`README.md has ${lines.length} lines, more than 60`);
  for (const needle of [LAKE_PATH, BACKUP_PATH]) if (!text.includes(needle)) problems.push(`README.md does not contain ${needle}`);
  for (const dir of ["portfoliosight/", "web/", "deploy/", "scripts/", "data/", "docs/"]) if (!text.includes(dir)) problems.push(`README.md does not name ${dir} in its layout`);
  for (const command of ["ruff check", "pyright", "pytest", "npm run lint", "npm run typecheck", "npm test", "scripts/smoke.sh", "scripts/deploy_ks001.sh"]) {
    if (!text.includes(command)) problems.push(`README.md does not give the command ${command}`);
  }
  lines.forEach((line, index) => {
    const around = lines.slice(Math.max(0, index - 1), index + 2).join("\n");
    if (line.includes(LAKE_PATH) && !/\blake\b/i.test(around.split(LAKE_PATH).join(""))) problems.push(`line ${index + 1}: the WSL working copy is not named as the lake`);
    if (line.includes(BACKUP_PATH) && !/\bback(ed)?[ -]?up\b/i.test(around)) problems.push(`line ${index + 1}: ${BACKUP_PATH} is not named as the backup`);
    if (line.split(BACKUP_PATH).join("").includes("/mnt/d")) {
      if (!/mirror/i.test(around)) problems.push(`line ${index + 1}: names /mnt/d other than as QSE's mirror`);
      if (/\/mnt\/d\S*\s+(is|as|holds|hosts)\s+the\s+(data\s*)?lake\b/.test(line)) problems.push(`line ${index + 1}: names /mnt/d as the lake`);
    }
  });
  return problems;
}

/** Appendix B's items plus the tester-login item (run rule 10) that ROADMAP.md must carry. */
export const ROADMAP_ITEMS = ["Paid tier", "Data license", "exact-ENB", "FERS planner", "authorized email domains", "one-time code", "30-day session"];

// ── Pacing of live tensor builds ─────────────────────────────────────────────

/**
 * The site's allowance of tensor build requests per client address: 5 POSTs to /api/tensors in
 * any 60 s (POSTS_PER_MINUTE and WINDOW_SECONDS, portfoliosight/api/limiter.py:10-11; applied at
 * portfoliosight/api/app.py:273). The 6th inside the window answers 429, and the page does not
 * retry by itself. Keep in step with limiter.py.
 */
export const TENSOR_POST_LIMIT = { posts: 5, windowMs: 60_000 } as const;

/** Slack on top of the window. An answered request is stamped after the server counted it; one still in flight is stamped as it left, before the server counted it, and this covers that gap. */
export const TENSOR_POST_MARGIN_MS = 2_000;

/** True for a request that asks the service to build a tensor (the only calls the allowance counts). */
export function isTensorBuildPost(method: string, url: string): boolean {
  return method.toUpperCase() === "POST" && new URL(url).pathname === "/api/tensors";
}

/**
 * The stamps of the record, one per request. A line is `<id> <ms>`; a request is stamped when it
 * leaves and again when it is answered (same id), and counts once at the later stamp. A request
 * whose worker died before the answer counts at the stamp it left with. Other lines are skipped.
 */
export function parseTensorPostLedger(text: string): number[] {
  const latest = new Map<string, number>();
  for (const line of text.split("\n")) {
    const found = /^(\S+) (\d+)$/.exec(line.trim());
    if (found) latest.set(found[1], Math.max(latest.get(found[1]) ?? 0, Number(found[2])));
  }
  return [...latest.values()];
}

/**
 * Milliseconds to wait from `now` before `count` more tensor POSTs can go out without the
 * site's allowance refusing one, given the stamps `sentAt` of those already sent. A sent request
 * keeps counting until the window plus the margin has passed. 0 when `count` more fit now. A
 * stamp later than `now` is from another clock (another boot's monotonic reading) and is ignored.
 */
export function pacingDelayMs(sentAt: readonly number[], now: number, count = 1): number {
  const { posts, windowMs } = TENSOR_POST_LIMIT;
  if (!Number.isInteger(count) || count < 1 || count > posts) throw new RangeError(`a batch of ${count} tensor POSTs cannot fit the allowance of ${posts}`);
  const holdMs = windowMs + TENSOR_POST_MARGIN_MS;
  const counting = sentAt.filter((at) => at > now - holdMs && at <= now).sort((a, b) => a - b);
  const excess = counting.length + count - posts;
  return excess <= 0 ? 0 : counting[excess - 1] + holdMs - now;
}

// ── The Access application against the desired state (spec 4.12, 6.3) ─────────

export const ACCESS_SESSION = "720h";
export const SMOKE_POLICY = "Smoke tests";
export const TESTERS_POLICY = "Testers";

/** What the environment file and the two level files say the account holds: the apex, and how many of each kind of rule. */
export type AccessExpectation = { apex: string; clientIds: number; domains: number; emails: number };

/** How many distinct, non-empty entries a comma-separated setting lists, as scripts/cloudflare_access.py reads PS_ACCESS_DOMAINS. */
export function countListed(raw: string | undefined): number {
  return new Set((raw ?? "").split(",").map((entry) => entry.trim()).filter((entry) => entry !== "")).size;
}

/** How many distinct addresses the texts of the level files list together, as scripts/cloudflare_access.py reads testers.txt and full.txt. */
export function countAddresses(...files: string[]): number {
  const entries = files.flatMap((text) => text.split("\n")).map((line) => line.trim().toLowerCase());
  return new Set(entries.filter((entry) => entry !== "" && !entry.startsWith("#"))).size;
}

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);

/** Host and path of a URI, lower-cased, scheme dropped (scripts/cloudflare_access.py `_split_uri`). */
function splitUri(uri: string): { host: string; path: string } {
  const text = uri.trim().toLowerCase();
  const rest = text.includes("://") ? text.slice(text.indexOf("://") + 3) : text;
  const slash = rest.indexOf("/");
  return slash < 0 ? { host: rest, path: "" } : { host: rest.slice(0, slash), path: rest.slice(slash) };
}

/**
 * Every public hostname or URI an application protects, lower-cased, once each, read as the
 * runbook's readback check 1 reads them: the `uri` of each destination of type public (a
 * destination without a type is public), then `self_hosted_domains`, then `domain`.
 */
export function accessAppUris(app: Record<string, unknown>): string[] {
  const found: unknown[] = [];
  for (const destination of Array.isArray(app.destinations) ? app.destinations : []) {
    if (isRecord(destination) && (destination.type ?? "public") === "public") found.push(destination.uri);
  }
  if (Array.isArray(app.self_hosted_domains)) found.push(...app.self_hosted_domains);
  found.push(app.domain);
  const uris: string[] = [];
  for (const uri of found) {
    if (typeof uri !== "string") continue;
    const { host, path } = splitUri(uri);
    if (host !== "" && !uris.includes(host + path)) uris.push(host + path);
  }
  return uris;
}

/** Does a hostname pattern of an application ("*" and "?" are wildcards) match this host? */
function globMatches(pattern: string, host: string): boolean {
  const source = [...pattern].map((char) => (char === "*" ? ".*" : char === "?" ? "." : char.replace(/[.+^${}()|[\]\\]/g, "\\$&"))).join("");
  return new RegExp(`^${source}$`).test(host);
}

/**
 * Compares one policy of the application with its desired state: its name, its decision, an
 * include list made only of rules with exactly one key, each key in `allowed` and as many rules of
 * each key as `allowed` says, and nothing in require or exclude. Counts and fixed words only.
 */
function policyProblems(position: number, policy: unknown, name: string, decision: string, allowed: Record<string, number>): string[] {
  const label = `policy ${position} (${name})`;
  if (!isRecord(policy)) return [`${label} is missing`];
  const problems: string[] = [];
  if (policy.name !== name) problems.push(`policy ${position} is not named ${name}`);
  if (policy.decision !== decision) problems.push(`${label} has a decision other than ${decision}`);
  if (!Array.isArray(policy.include)) problems.push(`${label} has no include list`);
  else {
    const found: Record<string, number> = {};
    let foreign = 0;
    for (const rule of policy.include) {
      const keys = isRecord(rule) ? Object.keys(rule) : [];
      if (keys.length === 1 && Object.hasOwn(allowed, keys[0])) found[keys[0]] = (found[keys[0]] ?? 0) + 1;
      else foreign += 1;
    }
    if (foreign > 0) problems.push(`${label} has ${foreign} include rules outside the allowed set`);
    for (const [key, count] of Object.entries(allowed)) {
      if ((found[key] ?? 0) !== count) problems.push(`${label} has ${found[key] ?? 0} ${key} rules, not ${count}`);
    }
  }
  for (const list of ["require", "exclude"] as const) {
    const rules = policy[list];
    const count = rules === undefined || rules === null ? 0 : Array.isArray(rules) ? rules.length : 1;
    if (count > 0) problems.push(`${label} has ${count} ${list} rules, not 0`);
  }
  return problems;
}

function ourAppProblems(app: Record<string, unknown>, want: AccessExpectation): string[] {
  const problems: string[] = [];
  if (app.type !== "self_hosted") problems.push("the application's type is not self_hosted");
  if (app.session_duration !== ACCESS_SESSION) problems.push(`the application's session_duration is not ${ACCESS_SESSION}`);
  const uris = accessAppUris(app);
  if (uris.length !== 1) problems.push(`the application protects ${uris.length} distinct hostnames or paths, not 1`);
  const nonPublic = (Array.isArray(app.destinations) ? app.destinations : []).filter((destination) => !isRecord(destination) || (destination.type ?? "public") !== "public").length;
  if (nonPublic > 0) problems.push(`non-public destinations on the application: ${nonPublic}, not 0`);
  const policies = Array.isArray(app.policies) ? app.policies : [];
  if (policies.length !== 2) problems.push(`policies on the application: ${policies.length}, not 2`);
  problems.push(...policyProblems(1, policies[0], SMOKE_POLICY, "non_identity", { service_token: want.clientIds }));
  problems.push(...policyProblems(2, policies[1], TESTERS_POLICY, "allow", { email_domain: want.domains, email: want.emails }));
  if (want.domains + want.emails === 0) problems.push("no tester domain and no tester address are set in the environment and the level files");
  return problems;
}

/**
 * The public pricing page's application (scripts/cloudflare_public_page.py): exactly its two paths and
 * one policy that lets everyone through.
 */
function isPublicPage(app: Record<string, unknown>, apex: string): boolean {
  const uris = accessAppUris(app).sort();
  const policies = Array.isArray(app.policies) ? app.policies : [];
  return (
    uris.length === 2 &&
    uris[0] === `${apex}/api/access-requests` &&
    uris[1] === `${apex}/pricing` &&
    policies.length === 1 &&
    policyProblems(1, policies[0], "PortfolioSight public pages", "bypass", { everyone: 1 }).length === 0
  );
}

/**
 * The differences between the account's applications (the answer of `GET /accounts/<id>/access/apps?per_page=1000`)
 * and the desired state of spec 4.12, as sentences that carry counts and fixed words only: never an
 * address, a domain, a name or an id of the account. Empty when the account matches.
 *
 * An allow-list: the one application on the apex has exactly that hostname, type self_hosted, a
 * session of ACCESS_SESSION, and exactly two policies in order, `Smoke tests` (decision
 * non_identity, only service_token rules, one per Client ID) and `Testers` (decision allow, only
 * email_domain and email rules, as many of each as the environment and the level files list), require and exclude
 * empty; and no other application protects the apex with a path, or www, or api, or any pattern
 * that matches one of those three hosts (the one-hostname rule of scripts/cloudflare_access.py),
 * except one application for the public pricing page and its form (`isPublicPage`).
 * The listing is trusted only when it is one page.
 */
export function accessAppProblems(listing: unknown, want: AccessExpectation): string[] {
  if (!isRecord(listing) || listing.success !== true || !Array.isArray(listing.result) || !listing.result.every(isRecord)) {
    return ["the answer is not a successful listing of applications"];
  }
  const problems: string[] = [];
  const pages = isRecord(listing.result_info) ? listing.result_info.total_pages : undefined;
  if (pages !== 1) problems.push(`the listing is not a single page (pages: ${typeof pages === "number" ? pages : "not reported"})`);
  const apex = want.apex.toLowerCase();
  const family = [apex, `www.${apex}`, `api.${apex}`];
  const onApex: Record<string, unknown>[] = [];
  let covering = 0;
  let publicPages = 0;
  for (const app of listing.result as Record<string, unknown>[]) {
    if (isPublicPage(app, apex) && (publicPages += 1) === 1) continue;
    for (const uri of accessAppUris(app)) {
      const { host, path } = splitUri(uri);
      if (host === apex && path === "") onApex.push(app);
      else if (host === apex || family.some((member) => globMatches(host, member))) covering += 1;
    }
  }
  if (covering > 0) problems.push(`hostnames of applications that cover the site's hosts beyond its exact hostname: ${covering}`);
  if (onApex.length !== 1) problems.push(`applications on the site's hostname: ${onApex.length}, not 1`);
  else problems.push(...ourAppProblems(onApex[0], want));
  return problems;
}
